#
# Routes over an agent's production data: its calls, the funnel, and flagged issues.
# All read only.
#
#   GET /agents/{id}/calls             summaries, newest first
#   GET /agents/{id}/calls/{call id}   one record (`CallRecord`)
#   GET /agents/{id}/funnel?version=   the funnel over its production calls
#   GET /agents/{id}/feedback          flagged issues, oldest first
#

from contextlib import contextmanager
from typing import Optional

from fastapi import APIRouter, HTTPException

from calls import FlaggedIssue, Funnel, funnel
from runtime import CallRecord
from storage import CallLog, FeedbackStore, UnknownAgentError, UnknownCallError

from .call_models import CallSummary


def create_call_router(calls: CallLog, feedback: FeedbackStore) -> APIRouter:
    """Read routes for an agent's calls, their funnel, and its flagged issues."""
    router = APIRouter(generate_unique_id_function=lambda route: route.name)

    @router.get("/agents/{agent_id}/calls", response_model=list[CallSummary])
    async def list_calls(agent_id: str):
        with _not_found():
            # `reversed` walks a list from the end: the store lists oldest first.
            return [_summary(record) for record in reversed(calls.list_calls(agent_id))]

    @router.get("/agents/{agent_id}/calls/{call_id}", response_model=CallRecord)
    async def get_call(agent_id: str, call_id: str):
        with _not_found():
            return calls.get_call(agent_id, call_id)

    @router.get("/agents/{agent_id}/funnel", response_model=Funnel)
    async def get_funnel(agent_id: str, version: Optional[int] = None):
        """Counts over the agent's production calls: all versions, or the one named."""
        with _not_found():
            return funnel(calls.list_calls(agent_id), version)

    @router.get("/agents/{agent_id}/feedback", response_model=list[FlaggedIssue])
    async def list_feedback(agent_id: str):
        with _not_found():
            return feedback.list_feedback(agent_id)

    return router


def _summary(record: dict) -> CallSummary:
    nodes = record.get("nodes", [])
    return CallSummary(
        id=record["id"],
        started_at=record["started_at"],
        ended_at=record["ended_at"],
        target=record["target"],
        version=record.get("version"),
        ended_by=record.get("ended_by"),
        last_node=nodes[-1] if nodes else None,
        turns=sum(1 for t in record.get("transcript", []) if t["role"] in ("user", "assistant")),
        source=record.get("source"),
    )


@contextmanager
def _not_found():
    """Turn an unknown agent or call id into a 404 response."""
    try:
        yield
    except (UnknownAgentError, UnknownCallError) as error:
        raise HTTPException(404, f"Not found: {error}") from error
