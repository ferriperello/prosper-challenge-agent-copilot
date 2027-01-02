#
# Request and response bodies for the Copilot's routes. The conversation is sent
# without the model's own items (encrypted reasoning and raw tool output), which
# only the loop reads; the proposal is sent with its diff and issues.
#

from typing import Any, Literal

from pydantic import BaseModel

from copilot.diff import GraphDiff
from copilot.conversation import Turn

from .models import AgentGraph, IssueModel, Position


class MessageRequest(BaseModel):
    text: str


class ProposalView(BaseModel):
    base: AgentGraph
    graph: AgentGraph
    diff: GraphDiff
    issues: list[IssueModel]
    # Scenarios the Copilot wrote, saved to the agent on Accept.
    scenarios: list[dict[str, Any]]
    # The latest results on the proposal's graph, by scenario id.
    results: dict[str, Any]
    summary: str | None
    # Flagged issues it addresses, marked on Accept.
    addresses: list[str]
    # Card positions it moved, by node name; saved into the layout on Accept.
    layout: dict[str, Position]


class ConversationView(BaseModel):
    id: str
    agent_id: str
    started_at: str
    status: Literal["idle", "running", "error"]
    turns: list[Turn]
    proposal: ProposalView | None
