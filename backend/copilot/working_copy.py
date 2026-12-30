#
# The Copilot's working copy of an agent: the graph it edits, apart from the
# user's draft, and the validator's issues after every edit, so the Copilot
# learns at once what an edit broke, as a compiler would tell it. It also records
# renames as they happen, so the diff against the starting graph can show them.
#

from collections.abc import Collection

from agent_builder import Issue, validate
from api.models import AgentGraph

from .diff import GraphDiff, Renames, diff
from .edits import Edit, RemoveEdge, RemoveNode, UpdateEdge, UpdateNode, WriteGraph, apply


class WorkingCopy:
    """A graph that changes only through edits, the graph it started from, and the renames between them."""

    def __init__(
        self,
        base: AgentGraph,
        tool_names: Collection[str],
        graph: AgentGraph | None = None,
        renames: Renames | None = None,
    ):
        # `graph` and `renames` restore a working copy stored part-way through.
        self.base = base
        self.tool_names = tool_names
        self.graph = graph if graph is not None else base.model_copy(deep=True)
        self.renames = renames if renames is not None else Renames()

    def edit(self, edit: Edit) -> list[Issue]:
        """Apply `edit` and return the new graph's issues; an `EditError` leaves everything unchanged."""
        # `apply` raises before anything is assigned, so a refused edit changes nothing.
        self.graph = apply(self.graph, edit)
        self._track(edit)
        return self.issues()

    def issues(self) -> list[Issue]:
        return validate(self.graph.model_dump(exclude_none=True), self.tool_names)

    def diff(self) -> GraphDiff:
        """What the edits changed since the starting graph."""
        return diff(self.base, self.graph, self.renames)

    def _track(self, edit: Edit) -> None:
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
