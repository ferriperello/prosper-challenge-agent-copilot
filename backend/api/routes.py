#
# The editor's routes. `create_router` receives the storage and the tools, so
# the server and the tests each pass their own.
#

# `contextmanager` turns a generator into something usable in a `with` block:
# code before `yield` runs on entry, and an exception inside the block surfaces at `yield`.
from contextlib import contextmanager

# `asdict` turns a dataclass instance into a dict of its fields.
from dataclasses import asdict
from typing import Mapping

# `APIRouter` groups routes; the server adds them to its app with `include_router`.
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from agent_builder import has_errors, validate
from agent_builder.schema import DEFAULT_MODEL, DEFAULT_VOICE_ID
from agent_builder.tool import Tool
from storage import AgentStore, UnknownAgentError

from .models import (
    AgentDetail,
    AgentGraph,
    AgentSummary,
    CreateAgentRequest,
    DraftUpdate,
    IssueModel,
    IssuesResponse,
    ToolInfo,
    ValidateRequest,
    VersionSaved,
)


def create_router(store: AgentStore, tools: Mapping[str, Tool]) -> APIRouter:
    """Routes for listing, creating, editing, validating and versioning agents."""
    # Each OpenAPI operation is named after its route function, such as
    # `list_agents`, so the generated TypeScript client gets `listAgents`.
    router = APIRouter(generate_unique_id_function=lambda route: route.name)

    def issues_of(graph: dict) -> list[IssueModel]:
        return [IssueModel(**asdict(issue)) for issue in validate(graph, tools.keys())]

    # Routes are `async def`: they run one at a time on the event loop, so storage calls never overlap.

    # A decorator such as `@router.get(path)` registers the function below it as
    # the handler for that method and path; `response_model` sets the response schema.
    @router.get("/agents", response_model=list[AgentSummary])
    async def list_agents():
        return [AgentSummary(id=i, name=store.get_draft(i).get("name")) for i in store.list_agents()]

    @router.post("/agents", response_model=AgentSummary, status_code=201)
    async def create_agent(request: CreateAgentRequest):
        # A new agent starts as one greeting node that ends the call.
        agent_id = store.create_agent(request.name, _starter_graph(request.name))
        return AgentSummary(id=agent_id, name=request.name)

    # `response_model_exclude_unset` leaves out fields the stored graph doesn't
    # have, so the editor doesn't send back defaults that were never there.
    @router.get("/agents/{agent_id}", response_model=AgentDetail, response_model_exclude_unset=True)
    async def get_agent(agent_id: str):
        with _not_found():
            graph = store.get_draft(agent_id)
            return AgentDetail(
                id=agent_id,
                graph=AgentGraph.model_validate(graph),
                layout=store.get_layout(agent_id),
                versions=store.list_versions(agent_id),
                issues=issues_of(graph),
            )

    @router.put("/agents/{agent_id}/draft", response_model=IssuesResponse, response_model_exclude_unset=True)
    async def save_draft(agent_id: str, update: DraftUpdate):
        """Write only the fields sent, so a layout save never overwrites a graph changed elsewhere."""
        with _not_found():
            if update.graph is not None:
                store.save_draft(agent_id, _raw(update.graph))
            if update.layout is not None:
                store.save_layout(agent_id, {name: p.model_dump() for name, p in update.layout.items()})
            return IssuesResponse(issues=issues_of(store.get_draft(agent_id)))

    @router.post(
        "/agents/{agent_id}/versions",
        response_model=VersionSaved,
        status_code=201,
        responses={422: {"model": IssuesResponse}},
    )
    async def save_version(agent_id: str):
        """Save the draft as a new version; refused with the issues when it has errors."""
        with _not_found():
            issues = issues_of(store.get_draft(agent_id))
            if has_errors(issues):
                body = IssuesResponse(issues=issues).model_dump(exclude_unset=True)
                return JSONResponse(status_code=422, content=body)
            return VersionSaved(version=store.save_version(agent_id))

    @router.post("/agents/validate", response_model=IssuesResponse, response_model_exclude_unset=True)
    async def validate_graph(request: ValidateRequest):
        """Issues of a graph, without storing anything."""
        return IssuesResponse(issues=issues_of(_raw(request.graph)))

    @router.get("/tools", response_model=list[ToolInfo])
    async def list_tools():
        return [
            ToolInfo(name=t.name, description=t.description, properties=t.properties, required=t.required)
            for t in tools.values()
        ]

    return router


@contextmanager
def _not_found():
    """Turn an unknown agent id into a 404 response."""
    try:
        yield
    except UnknownAgentError as error:
        # `raise ... from error` keeps the original exception attached, for logs.
        raise HTTPException(404, f"No agent '{error}'.") from error


def _starter_graph(name: str) -> dict:
    """The graph a new agent starts with: valid, and callable right away."""
    return {
        "name": name,
        # Written out, so the editor shows them, and the same as every other agent's.
        "voice_id": DEFAULT_VOICE_ID,
        "model": DEFAULT_MODEL,
        "persona": (
            "You are a helpful phone assistant. Your responses are spoken aloud, so avoid "
            "emojis, lists, or anything that can't be read out. Keep replies short."
        ),
        "initial_node": "greeting",
        "nodes": [
            {
                "name": "greeting",
                "task_messages": [
                    {"role": "developer", "content": "Greet the caller warmly and ask how you can help."}
                ],
                "end": True,
            }
        ],
    }


def _raw(graph: AgentGraph) -> dict:
    """The graph as the stored JSON: only the keys that were sent, and no nulls."""
    return graph.model_dump(exclude_unset=True, exclude_none=True)
