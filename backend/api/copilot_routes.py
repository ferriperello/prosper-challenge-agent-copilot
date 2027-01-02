#
# The Copilot's routes:
#
#   GET  /agents/{id}/copilot            the current conversation, with its proposal
#   POST /agents/{id}/copilot/messages   send a message; starts a round (409 while one runs)
#   GET  /agents/{id}/copilot/events     SSE: the latest round's events after `after`, or
#                                        after the Last-Event-ID header a reconnect sends
#   POST /agents/{id}/copilot/accept     put the proposal in the draft; 409 if the draft
#                                        changed since the proposal's base
#   POST /agents/{id}/copilot/discard    drop the proposal
#   POST /agents/{id}/copilot/new        start a new conversation; the old one stays on disk
#

import json
from contextlib import contextmanager
from dataclasses import asdict

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse

from copilot.working_copy import WorkingCopy
from copilot.conversation import Conversation
from copilot.service import CopilotService, DraftChanged, IssueGone, NoProposal, ProposalHasErrors, RoundRunning
from storage import UnknownAgentError

from .copilot_models import ConversationView, MessageRequest, ProposalView
from .models import IssueModel


def create_copilot_router(copilot: CopilotService) -> APIRouter:
    router = APIRouter(generate_unique_id_function=lambda route: route.name)

    def view(conversation: Conversation) -> ConversationView:
        proposal = conversation.proposal
        proposal_view = None
        if proposal:
            copy = WorkingCopy(proposal.base, copilot.deps.catalog.keys(), proposal.graph, proposal.renames)
            proposal_view = ProposalView(
                base=proposal.base,
                graph=proposal.graph,
                diff=copy.diff(),
                issues=[IssueModel(**asdict(i)) for i in copy.issues()],
                scenarios=proposal.scenarios,
                results=proposal.results,
                summary=proposal.summary,
                addresses=proposal.addresses,
                layout=proposal.layout,
            )
        return ConversationView(
            id=conversation.id,
            agent_id=conversation.agent_id,
            started_at=conversation.started_at,
            status=conversation.status,
            turns=conversation.turns,
            proposal=proposal_view,
        )

    @router.get("/agents/{agent_id}/copilot", response_model=ConversationView)
    async def get_conversation(agent_id: str):
        with _errors():
            return view(copilot.current(agent_id))

    @router.post("/agents/{agent_id}/copilot/messages", response_model=ConversationView, status_code=202)
    async def send_message(agent_id: str, request: MessageRequest):
        """Start a round on your message; follow it on the events route."""
        with _errors():
            return view(await copilot.send(agent_id, request.text))

    @router.get("/agents/{agent_id}/copilot/events")
    async def follow_events(agent_id: str, after: int | None = None, last_event_id: str | None = Header(None)):
        """Server-sent events of the latest round, from after the last id the browser has.

        Each event is `id`, `event` (its type) and `data` (JSON). The stream ends with the
        round; with no round in memory, it ends at once.
        """
        # A browser's EventSource sends `Last-Event-ID` on its own when it reconnects.
        if after is None and last_event_id and last_event_id.isdigit():
            after = int(last_event_id)

        async def stream():
            async for event in copilot.feed.follow(agent_id, after):
                yield f"id: {event.id}\nevent: {event.type}\ndata: {json.dumps(event.data)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @router.post("/agents/{agent_id}/copilot/accept", response_model=ConversationView)
    async def accept_proposal(agent_id: str):
        with _errors():
            return view(copilot.accept(agent_id))

    @router.post("/agents/{agent_id}/copilot/discard", response_model=ConversationView)
    async def discard_proposal(agent_id: str):
        with _errors():
            return view(copilot.discard(agent_id))

    @router.post("/agents/{agent_id}/copilot/new", response_model=ConversationView)
    async def new_conversation(agent_id: str):
        with _errors():
            return view(copilot.start_new(agent_id))

    return router


@contextmanager
def _errors():
    """Turn the Copilot's refusals into HTTP errors."""
    try:
        yield
    except UnknownAgentError:
        raise HTTPException(status_code=404, detail="No such agent.")
    except NoProposal:
        raise HTTPException(status_code=404, detail="There is no proposal.")
    except RoundRunning:
        raise HTTPException(status_code=409, detail="The Copilot is still working on the last message.")
    except DraftChanged:
        raise HTTPException(
            status_code=409, detail="The draft changed since the proposal was made; discard it and ask again."
        )
    except ProposalHasErrors:
        raise HTTPException(status_code=409, detail="The proposal has errors; ask the Copilot to fix them.")
    except IssueGone:
        raise HTTPException(
            status_code=409, detail="A flagged issue the proposal addresses no longer exists; discard it and ask again."
        )
