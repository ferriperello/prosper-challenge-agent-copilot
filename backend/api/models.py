#
# Request and response bodies for the editor API. FastAPI publishes them in its
# OpenAPI description, from which the frontend's TypeScript client is generated.
#

# `Any` is the type hint for "any value at all".
from typing import Any, Literal

# `BaseModel` is pydantic's base class: annotated fields become a parsed and
# checked data class, and FastAPI turns it into JSON schema.
from pydantic import BaseModel, ConfigDict

# ---- the agent graph, as the editor holds it -------------------------------
#
# A draft may be incomplete, so every field is optional here. Completeness is
# the validator's job, which reports it as issues instead of rejecting the request.
# The models are typed, so the generated client knows the shape, and lenient, so drafts can be incomplete.


class EdgeModel(BaseModel):
    # `extra="allow"` keeps keys this model doesn't name, so they survive a round trip.
    model_config = ConfigDict(extra="allow")

    function: str | None = None
    description: str | None = None
    target: str | None = None
    properties: dict[str, Any] = {}
    required: list[str] = []


class NodeModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = None
    task_messages: list[dict[str, Any]] = []
    role_message: str | None = None
    edges: list[EdgeModel] = []
    tools: list[str] = []
    pre_actions: list[dict[str, Any]] = []
    post_actions: list[dict[str, Any]] = []
    end: bool = False


class AgentGraph(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = None
    initial_node: str | None = None
    nodes: list[NodeModel] = []
    persona: str | None = None
    voice_id: str | None = None
    model: str | None = None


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
