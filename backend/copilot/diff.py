#
# What changed between two graphs: the Copilot's proposal shows it, and the
# Changes tab lists it. Nodes match by name and edges by node and function, after
# undoing the renames the working copy recorded, so a renamed node is one change
# "renamed from", not one node removed and another added.
#

from typing import Any, Literal

from pydantic import BaseModel

from agent_builder import AgentGraph, EdgeModel, NodeModel


class Renames(BaseModel):
    """The names that changed since the starting graph: each current name, and the name it had there.

    Only renamed nodes and edges are listed. A chain `a → b → c` is kept as `c` from
    `a`; renaming back to the old name drops the entry.
    """

    # Current node name → its name in the starting graph.
    nodes: dict[str, str] = {}
    # Current node name → {current function → its function in the starting graph}.
    edges: dict[str, dict[str, str]] = {}

    def rename_node(self, old: str, new: str) -> None:
        origin = self.nodes.pop(old, old)
        if origin != new:
            self.nodes[new] = origin
        # The node's edge renames move with it.
        if old in self.edges:
            self.edges[new] = self.edges.pop(old)

    def rename_edge(self, node: str, old: str, new: str) -> None:
        functions = self.edges.setdefault(node, {})
        origin = functions.pop(old, old)
        if origin != new:
            functions[new] = origin
        if not functions:
            del self.edges[node]

    def remove_node(self, name: str) -> None:
        self.nodes.pop(name, None)
        self.edges.pop(name, None)

    def remove_edge(self, node: str, function: str) -> None:
        functions = self.edges.get(node, {})
        functions.pop(function, None)
        if node in self.edges and not functions:
            del self.edges[node]

    def clear(self) -> None:
        self.nodes.clear()
        self.edges.clear()

    def node_origin(self, name: str) -> str | None:
        """The node's name in the starting graph, or None for a node that is new there."""
        if name in self.nodes:
            return self.nodes[name]
        # A name that a renamed node had belongs to that node; this one is new.
        if name in self.nodes.values():
            return None
        return name

    def edge_origin(self, node: str, function: str) -> str | None:
        """The edge's function in the starting graph, or None for an edge that is new there."""
        functions = self.edges.get(node, {})
        if function in functions:
            return functions[function]
        if function in functions.values():
            return None
        return function


class FieldChange(BaseModel):
    field: str
    # `Any` because a field may be text, a list of tool names, a flag or a schema.
    before: Any = None
    after: Any = None


class NodeChange(BaseModel):
    # The node's name after the change, or before it for a removed node.
    node: str
    change: Literal["added", "removed", "changed"]
    renamed_from: str | None = None
    fields: list[FieldChange] = []


class EdgeChange(BaseModel):
    # The node's and the function's names after the change, or before it when removed.
    node: str
    function: str
    change: Literal["added", "removed", "changed"]
    renamed_from: str | None = None
    fields: list[FieldChange] = []


class GraphDiff(BaseModel):
    agent: list[FieldChange] = []
    nodes: list[NodeChange] = []
    edges: list[EdgeChange] = []


def diff(before: AgentGraph, after: AgentGraph, renames: Renames | None = None) -> GraphDiff:
    """Every field that differs between `before` and `after`, in `after`'s order, then what was removed."""
    renames = renames or Renames()
    result = GraphDiff(agent=_agent_changes(before, after, renames))
    # The first node with each name, as edges to a duplicated name go to it.
    old_nodes = {}
    for node in before.nodes:
        old_nodes.setdefault(node.name, node)
    matched: set[str | None] = set()

    for node in after.nodes:
        origin = renames.node_origin(node.name) if node.name is not None else None
        old = old_nodes.get(origin) if origin is not None else None
        if old is None or origin in matched:
            result.nodes.append(NodeChange(node=node.name or "", change="added"))
            result.edges.extend(_edge_changes(node, None, renames))
            continue
        matched.add(origin)
        fields = _changed_fields(_node_fields(old), _node_fields(node))
        renamed_from = origin if origin != node.name else None
        if fields or renamed_from:
            result.nodes.append(
                NodeChange(node=node.name or "", change="changed", renamed_from=renamed_from, fields=fields)
            )
        result.edges.extend(_edge_changes(node, old, renames))

    for name, old in old_nodes.items():
        if name not in matched:
            result.nodes.append(NodeChange(node=name or "", change="removed"))
            result.edges.extend(
                EdgeChange(node=name or "", function=e.function or "", change="removed") for e in old.edges
            )
    return result


def _agent_changes(before: AgentGraph, after: AgentGraph, renames: Renames) -> list[FieldChange]:
    old = before.model_dump(exclude={"nodes"})
    new = after.model_dump(exclude={"nodes"})
    # An initial node that only followed a rename hasn't changed.
    if after.initial_node is not None and renames.node_origin(after.initial_node) == before.initial_node:
        new["initial_node"] = before.initial_node
    return _changed_fields(old, new)


def _edge_changes(node: NodeModel, old: NodeModel | None, renames: Renames) -> list[EdgeChange]:
    """The edge changes out of `node`, compared with `old`, the same node in the starting graph."""
    name = node.name or ""
    old_edges = {e.function: e for e in old.edges} if old else {}
    matched: set[str | None] = set()
    changes = []
    for edge in node.edges:
        origin = renames.edge_origin(name, edge.function) if old and edge.function is not None else None
        previous = old_edges.get(origin) if origin is not None else None
        if previous is None or origin in matched:
            changes.append(EdgeChange(node=name, function=edge.function or "", change="added"))
            continue
        matched.add(origin)
        fields = _changed_fields(_edge_fields(previous), _edge_fields(edge))
        if not _same_target(edge.target, previous.target, renames):
            fields.insert(0, FieldChange(field="target", before=previous.target, after=edge.target))
        renamed_from = origin if origin != edge.function else None
        if fields or renamed_from:
            changes.append(
                EdgeChange(
                    node=name,
                    function=edge.function or "",
                    change="changed",
                    renamed_from=renamed_from,
                    fields=fields,
                )
            )
    for function in old_edges:
        if function not in matched:
            changes.append(EdgeChange(node=name, function=function or "", change="removed"))
    return changes


def _same_target(target: str | None, old_target: str | None, renames: Renames) -> bool:
    """Whether an edge still points at the node it pointed at, maybe under a new name."""
    if target is None:
        return old_target is None
    # A new node that took a renamed node's old name is not the node the edge meant.
    return renames.node_origin(target) == old_target


def _node_fields(node: NodeModel) -> dict:
    # Name and edges are compared on their own: the name by matching, edges one by one.
    return node.model_dump(exclude={"name", "edges"})


def _edge_fields(edge: EdgeModel) -> dict:
    # The function is compared by matching, and the target against renames.
    return edge.model_dump(exclude={"function", "target"})


def _changed_fields(old: dict, new: dict) -> list[FieldChange]:
    # `dict.fromkeys` keeps the keys in order and drops repeats: old's fields, then new ones.
    keys = dict.fromkeys([*old, *new])
    return [FieldChange(field=k, before=old.get(k), after=new.get(k)) for k in keys if old.get(k) != new.get(k)]
