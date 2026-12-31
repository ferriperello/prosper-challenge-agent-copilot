#
# The call record's shape, as pydantic models, for the API and the editor. The
# recorder (recorder.py) writes records as plain dicts; these models describe them,
# so a route can return a record and the generated client knows its fields.
#

# `Annotated[X, ...]` attaches extra information to a type; pydantic reads it.
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, Field


class TextTurn(BaseModel):
    """Something the caller ("user") or the agent ("assistant") said."""

    role: Literal["user", "assistant"]
    text: str


class FunctionCallTurn(BaseModel):
    """A function the agent called, a tool or a move to another node, in its place in the call."""

    role: Literal["function_call"]
    function: str
    args: dict[str, Any] = {}
    # None when the call ended before the function answered.
    result: Any = None


# `Field(discriminator="role")` tells pydantic to pick the model by the `role` value.
TranscriptEntry = Annotated[Union[TextTurn, FunctionCallTurn], Field(discriminator="role")]


class ToolCall(BaseModel):
    """A tool the agent ran; the checks read these."""

    tool: str
    args: dict[str, Any]
    result: dict[str, Any]


class CallRecord(BaseModel):
    """What happened in one call, voice or text."""

    # The id it's stored under; a record not stored yet, such as a scenario run's, has none.
    id: Optional[str] = None
    # "generated" for the mocked production calls made by scripts/generate_calls.py.
    source: Optional[str] = None
    agent_id: str
    target: Literal["draft", "latest", "proposal"]
    # The version a "latest" call ran, or a copy of the graph a "draft" or "proposal" call ran.
    version: Optional[int] = None
    graph: Optional[dict[str, Any]] = None
    started_at: str
    ended_at: str
    # None in records written before calls said how they ended.
    ended_by: Optional[Literal["agent", "caller", "turn_limit"]] = None
    nodes: list[str]
    tool_calls: list[ToolCall]
    transcript: list[TranscriptEntry]
