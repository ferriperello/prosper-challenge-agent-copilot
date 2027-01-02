#
# The Copilot's proposal: its change to an agent, apart from your draft until you
# accept it. It is the one type that changes its own data: every change goes through
# a method, and the methods keep the graph, the renames and the scenario results in
# step. An edit records the rename it makes, so the diff can show a renamed node as
# one change, and drops every result, since they tested a graph that no longer exists.
#

from collections.abc import Collection
from typing import Any

from pydantic import BaseModel

from agent_builder import AgentGraph, Issue, has_errors

from .diff import GraphDiff, Renames, diff
from .edits import Edit, RemoveEdge, RemoveNode, UpdateEdge, UpdateNode, WriteGraph, apply


class ProposalHasErrors(Exception):
    """The proposal's graph has errors, so it can't be proposed or become the draft."""

    def __init__(self, issues: list[Issue]):
        super().__init__("The proposal has errors.")
        self.issues = issues


class Proposal(BaseModel):
    """The Copilot's change, kept across rounds until it's accepted or discarded."""

    # The draft as it was when the proposal began, and the graph as the edits left it.
    base: AgentGraph
    graph: AgentGraph
    renames: Renames = Renames()
    # The latest results of the scenarios run against `graph` as it stands, by scenario id.
    results: dict[str, Any] = {}
    summary: str | None = None
    # Scenarios the Copilot wrote, part of the proposal like a pull request's tests:
    # runs include them, Accept saves them to the agent, Discard drops them.
    scenarios: list[dict[str, Any]] = []
    # The flagged issues it addresses, named when it's proposed; Accept marks each one.
    addresses: list[str] = []
    # New card positions by node name, as `{x, y}`, for the cards it moved. Shown on the
    # canvas while you review; Accept saves them into the agent's layout.
    layout: dict[str, dict[str, float]] = {}

    # `@classmethod` makes a method called on the class itself: `Proposal.from_draft(draft)`.
    @classmethod
    def from_draft(cls, draft: AgentGraph) -> "Proposal":
        """A proposal that changes nothing yet."""
        return cls(base=draft, graph=draft.model_copy(deep=True))

    def edit(self, edit: Edit, tool_names: Collection[str]) -> list[Issue]:
        """Apply one edit and return the graph's issues after it.

        A refused edit raises `EditError` and changes nothing: `apply` raises before
        anything here is assigned.
        """
        self.graph = apply(self.graph, edit)
        self._track(edit)
        self.results = {}
        return self.issues(tool_names)

    def issues(self, tool_names: Collection[str]) -> list[Issue]:
        return self.graph.issues(tool_names)

    def diff(self) -> GraphDiff:
        """What the proposal changes since `base`, with each rename as one change."""
        return diff(self.base, self.graph, self.renames)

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

    def record_results(self, summaries: list[dict[str, Any]], run_id: str) -> None:
        """Keep the results of a run on `graph` as it stands, each with the run it came from."""
        for summary in summaries:
            self.results[summary["id"]] = {**summary, "run_id": run_id}

    def move_cards(self, positions: dict[str, dict[str, float]]) -> None:
        """New card positions by node name. They don't touch the graph, so the results stay."""
        self.layout.update(positions)

    def mark_ready(self, summary: str, addresses: list[str], tool_names: Collection[str]) -> None:
        """Offer the proposal for review; refused with `ProposalHasErrors` while the graph has errors."""
        issues = self.issues(tool_names)
        if has_errors(issues):
            raise ProposalHasErrors(issues)
        self.summary = summary
        self.addresses = addresses

    def _track(self, edit: Edit) -> None:
        """Record the rename or removal an edit makes, for the diff."""
        # `match` compares `edit` against each pattern in turn; `UpdateNode(name=str() as
        # name)` matches an UpdateNode whose `name` is a string, and binds it to `name`.
        match edit:
            case UpdateNode(name=str() as name) if name != edit.node:
                self.renames.rename_node(edit.node, name)
            case UpdateEdge(rename=str() as rename) if rename != edit.function:
                self.renames.rename_edge(edit.node, edit.function, rename)
            case RemoveNode():
                self.renames.remove_node(edit.node)
            case RemoveEdge():
                self.renames.remove_edge(edit.node, edit.function)
            case WriteGraph():
                # A whole new graph says nothing about which node became which.
                self.renames.clear()
