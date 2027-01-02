#
# A conversation with the Copilot, as stored per agent: what was said, the tool
# steps it took, and the open proposal. One conversation is current per agent;
# "New conversation" keeps the old one on disk.
#

from typing import Any, Literal

from pydantic import BaseModel

from agent_builder import AgentGraph

from .proposal import Proposal


class ToolStep(BaseModel):
    """One tool call the Copilot made in a round, and what it got back."""

    call_id: str
    tool: str
    arguments: dict[str, Any]
    # What the Copilot read back: a result, the issues after an edit, or an error.
    result: Any = None
    error: str | None = None


class Turn(BaseModel):
    """One message in the conversation: yours, or the Copilot's with the steps before it."""

    role: Literal["user", "assistant"]
    text: str
    steps: list[ToolStep] = []
    at: str


class Conversation(BaseModel):
    id: str
    agent_id: str
    started_at: str
    turns: list[Turn] = []
    proposal: Proposal | None = None
    # A round runs while the Copilot works on your last message.
    status: Literal["idle", "running", "error"] = "idle"
    # The model's own items, as the Responses API returns them (reasoning, tool calls and
    # their results), sent back on every step so it keeps its train of thought. Kept here,
    # with `store=False`, so OpenAI keeps no conversation state between requests.
    items: list[dict[str, Any]] = []

    def open_proposal(self, draft: AgentGraph) -> Proposal:
        """The open proposal; the first change of a round opens one from `draft`."""
        if self.proposal is None:
            self.proposal = Proposal.from_draft(draft)
        return self.proposal
