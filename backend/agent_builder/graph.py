#
# The agent graph as the editor and the Copilot hold it: a draft, which may be
# incomplete. Every field is optional, so a half-built graph is a valid value;
# completeness is the validator's job, which reports it as issues instead of
# rejecting the graph. `AgentConfig` (schema.py) is the complete agent the builder
# compiles, and `validate` sits between the two.
#
# The API publishes these models in its OpenAPI description, so the generated client
# knows the shape.
#

from collections.abc import Collection

# `Any` is the type hint for "any value at all".
from typing import Any

# `BaseModel` is pydantic's base class: annotated fields become a parsed and checked
# data class. `ConfigDict(extra="allow")` keeps keys a model doesn't name.
from pydantic import BaseModel, ConfigDict

from .validation import Issue, validate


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

    def issues(self, tool_names: Collection[str]) -> list[Issue]:
        """Every issue in the graph, as the validator reports it; `tool_names` are the tools that exist."""
        # `exclude_none` leaves out unset fields, as a stored draft has them.
        return validate(self.model_dump(exclude_none=True), tool_names)
