#
# Request and response bodies for the editor API. FastAPI publishes them in its
# OpenAPI description, from which the frontend's TypeScript client is generated.
#

# `Any` is the type hint for "any value at all".
from typing import Any, Literal

# `BaseModel` is pydantic's base class: annotated fields become a parsed and
# checked data class, and FastAPI turns it into JSON schema.
from pydantic import BaseModel

# The agent graph lives in agent_builder; it's imported here for the responses below.
from agent_builder.graph import AgentGraph, EdgeModel, NodeModel  # noqa: F401


class Position(BaseModel):
    x: float
    y: float


# ---- responses and requests -------------------------------------------------


class IssueModel(BaseModel):
    severity: Literal["error", "warning"]
    message: str
    node: str | None = None
    function: str | None = None


class IssuesResponse(BaseModel):
    issues: list[IssueModel]


class AgentSummary(BaseModel):
    id: str
    name: str | None


class AgentDetail(BaseModel):
    id: str
    graph: AgentGraph
    layout: dict[str, Position]
    versions: list[int]
    issues: list[IssueModel]


class CreateAgentRequest(BaseModel):
    name: str


class DraftUpdate(BaseModel):
    """Either field may be left out; only the fields sent are written."""

    graph: AgentGraph | None = None
    layout: dict[str, Position] | None = None


class ValidateRequest(BaseModel):
    graph: AgentGraph


class VersionSaved(BaseModel):
    version: int


class ToolInfo(BaseModel):
    name: str
    description: str
    properties: dict[str, Any]
    required: list[str]
