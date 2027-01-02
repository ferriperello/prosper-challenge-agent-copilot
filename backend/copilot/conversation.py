#
# A conversation with the Copilot, as stored per agent: what was said, the tool
# steps it took, and the open proposal. One conversation is current per agent;
# "New conversation" keeps the old one on disk.
#

from typing import Any, Literal

from pydantic import BaseModel

from agent_builder import AgentGraph

from .diff import Renames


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


class Proposal(BaseModel):
    """The Copilot's change, apart from your draft until you accept it.

    Created from the draft at a round's first edit, and kept across rounds until it's
    accepted or discarded.
    """

    base: AgentGraph
    graph: AgentGraph
    renames: Renames = Renames()
    # The latest results of the scenarios run against `graph`, by scenario id. Only
    # results for the graph as it stands: `change_graph` and `put_scenario` drop the
    # ones they make stale.
    results: dict[str, Any] = {}
    summary: str | None = None
    # Scenarios the Copilot wrote, part of the proposal like a pull request's tests:
    # runs include them, Accept saves them to the agent, Discard drops them.
    scenarios: list[dict[str, Any]] = []
    # The flagged issues it addresses, named in `propose`; Accept marks each one addressed.
    addresses: list[str] = []
    # New card positions by node name, as `{x, y}`, for the nodes it moved. Shown on the
    # canvas while you review; Accept saves them into the agent's layout.
    layout: dict[str, dict[str, float]] = {}

    def change_graph(self, graph: AgentGraph) -> None:
        """Replace the graph. Every result was for the old graph, so all of them go."""
        self.graph = graph
        self.results = {}

    def put_scenario(self, scenario: dict[str, Any]) -> None:
        """Add a scenario, or replace the one with its id; a replaced scenario's result goes."""
        # `enumerate` yields (index, item); `next(..., None)` takes the first match or None.
        index = next((i for i, s in enumerate(self.scenarios) if s["id"] == scenario["id"]), None)
        if index is None:
            self.scenarios.append(scenario)
        else:
            self.scenarios[index] = scenario
            # `pop(key, None)` removes the key if it's there, and does nothing otherwise.
            self.results.pop(scenario["id"], None)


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
