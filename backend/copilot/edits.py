#
# Edits to an agent graph, addressed by node name and edge function, never by
# position. Each edit applies to a copy and returns the new graph, or raises
# `EditError` with a message the Copilot can act on; nothing changes on an error.
#
# An edit refuses only what would break addressing: a node or edge that isn't
# there, a name already taken (node names, and functions within a node), and an
# `edit_text` passage found zero times or more than once. Anything else applies,
# such as an edge to a node not added yet, and the validator reports it, so an
# agent can be built one edit at a time.
#
# Each edit is a pydantic model; its JSON schema is also the Copilot's tool schema.
#
# The graph is the API's lenient `AgentGraph`: the Copilot's working copy may be
# incomplete between two edits, as an editor draft may, and the validator reports
# what's missing instead of the edit refusing it.
#

# `Annotated` attaches extra information to a type; pydantic reads `Field(...)` from it.
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from agent_builder import AgentGraph, EdgeModel, NodeModel


class EditError(Exception):
    """An edit that can't be applied: an unknown name, or text that isn't there exactly once."""


class Strict(BaseModel):
    """A model that refuses fields it doesn't name, so a mistyped field is an error, not ignored."""

    model_config = ConfigDict(extra="forbid")


class TaskMessage(Strict):
    """One message the LLM gets on entering a node; a node may have several."""

    role: Literal["developer", "system", "user", "assistant"] = "developer"
    content: str


class NewEdge(Strict):
    """A transition out of a node: a function the LLM calls, when to call it, and where it goes."""

    function: str
    description: str
    target: str
    # Fields the LLM fills in when it calls the function, as JSON schema properties.
    properties: dict[str, Any] = {}
    required: list[str] = []


class NewNode(Strict):
    name: str
    task_messages: list[TaskMessage]
    role_message: str | None = None
    edges: list[NewEdge] = []
    tools: list[str] = []
    end: bool = False


class WriteGraph(Strict):
    """Replace the whole graph. Only for building an agent that has no nodes yet; otherwise use the smaller edits."""

    op: Literal["write_graph"] = "write_graph"
    graph: AgentGraph
    # `voice_id` and `model` are kept from the current graph when this one leaves them
    # out: the Copilot shouldn't change the voice or the LLM by accident.


class AddNode(Strict):
    op: Literal["add_node"] = "add_node"
    node: NewNode


class UpdateNode(Strict):
    """Change some fields of a node; a new `name` follows into edge targets and `initial_node`."""

    op: Literal["update_node"] = "update_node"
    node: str
    # Only the fields given change: `None`, the default, means "leave it".
    name: str | None = None
    task_messages: list[TaskMessage] | None = None
    role_message: str | None = None
    tools: list[str] | None = None
    end: bool | None = None


class RemoveNode(Strict):
    """Remove a node and the edges into it."""

    op: Literal["remove_node"] = "remove_node"
    node: str


class AddEdge(Strict):
    op: Literal["add_edge"] = "add_edge"
    node: str
    edge: NewEdge


class UpdateEdge(Strict):
    op: Literal["update_edge"] = "update_edge"
    node: str
    function: str
    # A new function name; it must stay unique among the node's edges and tools.
    rename: str | None = None
    description: str | None = None
    target: str | None = None
    properties: dict[str, Any] | None = None
    required: list[str] | None = None


class RemoveEdge(Strict):
    op: Literal["remove_edge"] = "remove_edge"
    node: str
    function: str


class UpdateAgent(Strict):
    """Change the agent's own fields: name, persona, initial node, voice, model."""

    op: Literal["update_agent"] = "update_agent"
    name: str | None = None
    persona: str | None = None
    initial_node: str | None = None
    voice_id: str | None = None
    model: str | None = None


class EditText(Strict):
    """Replace an exact passage that appears once, like a code editor's find and replace."""

    op: Literal["edit_text"] = "edit_text"
    # Where the passage must appear once: that node's texts (every task message, its
    # role message, its edge conditions and their field descriptions), or the agent's
    # persona when no node is given. A miss or several matches is an error naming where
    # each match is.
    node: str | None = None
    old: str
    new: str


# A discriminated union: pydantic picks the model by the value of `op`, so one tool
# call's arguments parse straight into the right edit.
Edit = Annotated[
    Union[
        WriteGraph,
        AddNode,
        UpdateNode,
        RemoveNode,
        AddEdge,
        UpdateEdge,
        RemoveEdge,
        UpdateAgent,
        EditText,
    ],
    Field(discriminator="op"),
]


def apply(graph: AgentGraph, edit: Edit) -> AgentGraph:
    """Return a new graph with `edit` applied, or raise `EditError`. `graph` is left as it is."""
    # A deep copy, so a change to the result never reaches the caller's graph.
    result = graph.model_copy(deep=True)
    # `match` picks the first `case` whose class the edit is an instance of.
    match edit:
        case WriteGraph():
            return _write_graph(graph, edit)
        case AddNode():
            _add_node(result, edit)
        case UpdateNode():
            _update_node(result, edit)
        case RemoveNode():
            _remove_node(result, edit)
        case AddEdge():
            _add_edge(result, edit)
        case UpdateEdge():
            _update_edge(result, edit)
        case RemoveEdge():
            node = _find_node(result, edit.node)
            node.edges.remove(_find_edge(node, edit.function))
        case UpdateAgent():
            # `exclude_none` leaves out the fields not given, and `op` is not a graph field.
            for field, value in edit.model_dump(exclude_none=True, exclude={"op"}).items():
                setattr(result, field, value)
        case EditText():
            _edit_text(result, edit)
    return result


def _write_graph(current: AgentGraph, edit: WriteGraph) -> AgentGraph:
    result = edit.graph.model_copy(deep=True)
    if result.voice_id is None:
        result.voice_id = current.voice_id
    if result.model is None:
        result.model = current.model
    return result


def _add_node(graph: AgentGraph, edit: AddNode) -> None:
    new = edit.node
    if not new.name.strip():
        raise EditError("A node needs a name.")
    if _node_or_none(graph, new.name):
        raise EditError(f"A node named '{new.name}' already exists.")
    functions = [e.function for e in new.edges] + new.tools
    duplicates = sorted({f for f in functions if functions.count(f) > 1})
    if duplicates:
        raise EditError(f"'{new.name}' would have more than one '{duplicates[0]}'.")
    graph.nodes.append(NodeModel.model_validate(new.model_dump(exclude_none=True)))


def _update_node(graph: AgentGraph, edit: UpdateNode) -> None:
    node = _find_node(graph, edit.node)
    if edit.name is not None and edit.name != edit.node:
        _rename_node(graph, node, edit.name)
    if edit.task_messages is not None:
        node.task_messages = [m.model_dump() for m in edit.task_messages]
    if edit.role_message is not None:
        node.role_message = edit.role_message
    if edit.tools is not None:
        _check_free(node, edit.tools, taken={e.function for e in node.edges})
        node.tools = edit.tools
    if edit.end is not None:
        node.end = edit.end


def _rename_node(graph: AgentGraph, node: NodeModel, name: str) -> None:
    if not name.strip():
        raise EditError("A node needs a name.")
    if _node_or_none(graph, name):
        raise EditError(f"A node named '{name}' already exists.")
    old = node.name
    # References follow the rename only when the old name was this node's alone, as in
    # the editor: with a duplicate, they can't tell which node they meant.
    follow = sum(1 for n in graph.nodes if n.name == old) == 1
    node.name = name
    if not follow:
        return
    for other in graph.nodes:
        for edge in other.edges:
            if edge.target == old:
                edge.target = name
    if graph.initial_node == old:
        graph.initial_node = name


def _remove_node(graph: AgentGraph, edit: RemoveNode) -> None:
    node = _find_node(graph, edit.node)
    graph.nodes.remove(node)
    # Edges into the node go with it, unless another node still answers to its name.
    if _node_or_none(graph, edit.node):
        return
    for other in graph.nodes:
        other.edges = [e for e in other.edges if e.target != edit.node]


def _add_edge(graph: AgentGraph, edit: AddEdge) -> None:
    node = _find_node(graph, edit.node)
    if not edit.edge.function.strip():
        raise EditError("An edge needs a function name.")
    _check_free(node, [edit.edge.function], taken=_functions(node))
    node.edges.append(EdgeModel.model_validate(edit.edge.model_dump()))


def _update_edge(graph: AgentGraph, edit: UpdateEdge) -> None:
    node = _find_node(graph, edit.node)
    edge = _find_edge(node, edit.function)
    if edit.rename is not None and edit.rename != edit.function:
        if not edit.rename.strip():
            raise EditError("An edge needs a function name.")
        _check_free(node, [edit.rename], taken=_functions(node) - {edit.function})
        edge.function = edit.rename
    for field in ("description", "target", "properties", "required"):
        value = getattr(edit, field)
        if value is not None:
            setattr(edge, field, value)


def _functions(node: NodeModel) -> set[str]:
    """Every function the LLM can call in `node`: its edges and its tools."""
    # `{... for ...}` builds a set, and `|` joins two sets.
    return {e.function for e in node.edges} | set(node.tools)


def _check_free(node: NodeModel, names: list[str], taken: set[str]) -> None:
    """Raise if any of `names` is in `taken`, or appears twice in `names`."""
    for name in names:
        if name in taken or names.count(name) > 1:
            raise EditError(f"'{node.name}' already has a function named '{name}'.")


# ---- edit_text -----------------------------------------------------------------


def _edit_text(graph: AgentGraph, edit: EditText) -> None:
    if not edit.old:
        raise EditError("The text to replace is empty.")
    # Each place text lives: where to name it in a message, how to read it, how to write it.
    places = _text_places(graph, edit.node)
    found = [(where, text, write) for where, text, write in places if edit.old in text]
    total = sum(text.count(edit.old) for _, text, _ in found)
    scope = f"'{edit.node}'" if edit.node else "the persona"
    if total == 0:
        raise EditError(f"The text was not found in {scope}.")
    if total > 1:
        spots = ", ".join(_spot(where, text.count(edit.old)) for where, text, _ in found)
        raise EditError(
            f"The text appears {total} times in {scope}: {spots}. Include more of it so it appears once."
        )
    _, text, write = found[0]
    write(text.replace(edit.old, edit.new))


def _spot(where: str, count: int) -> str:
    return f"{where} ({count} times)" if count > 1 else where


def _text_places(graph: AgentGraph, node_name: str | None):
    """Every text `edit_text` searches, as (where, text, setter)."""
    if node_name is None:
        return [("the persona", graph.persona or "", lambda v: setattr(graph, "persona", v))]
    node = _find_node(graph, node_name)
    places = []
    for i, message in enumerate(node.task_messages):
        content = message.get("content")
        if isinstance(content, str):
            # `m=message` binds the current message now; a plain closure would see the last one.
            places.append((f"task message {i + 1}", content, lambda v, m=message: m.__setitem__("content", v)))
    if node.role_message:
        places.append(("the role message", node.role_message, lambda v: setattr(node, "role_message", v)))
    for edge in node.edges:
        if edge.description:
            places.append(
                (f"the condition of '{edge.function}'", edge.description, lambda v, e=edge: setattr(e, "description", v))
            )
        for field, schema in edge.properties.items():
            if isinstance(schema, dict) and isinstance(schema.get("description"), str):
                places.append(
                    (
                        f"field '{field}' of '{edge.function}'",
                        schema["description"],
                        lambda v, s=schema: s.__setitem__("description", v),
                    )
                )
    return places


# ---- lookups ---------------------------------------------------------------------


def _node_or_none(graph: AgentGraph, name: str) -> NodeModel | None:
    # `next(generator, None)` gives the first match, or None when there is none.
    return next((n for n in graph.nodes if n.name == name), None)


def _find_node(graph: AgentGraph, name: str) -> NodeModel:
    node = _node_or_none(graph, name)
    if node is None:
        names = ", ".join(f"'{n.name}'" for n in graph.nodes) or "none"
        raise EditError(f"There is no node named '{name}'. Nodes: {names}.")
    return node


def _find_edge(node: NodeModel, function: str) -> EdgeModel:
    edge = next((e for e in node.edges if e.function == function), None)
    if edge is None:
        functions = ", ".join(f"'{e.function}'" for e in node.edges) or "none"
        raise EditError(f"'{node.name}' has no edge '{function}'. Its edges: {functions}.")
    return edge
