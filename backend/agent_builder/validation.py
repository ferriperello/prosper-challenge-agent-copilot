#
# Agent validation: checks an agent definition and reports every problem found,
# without raising. The editor shows the list, saving and calling refuse errors,
# and the builder refuses to compile a graph with errors.
#
# Three stages:
#   1. shape: the raw dict has the fields and container types that
#      AgentConfig.from_dict needs, so building it cannot fail;
#   2. content: what from_dict copies without reading, but OpenAI refuses when a call
#      starts: each edge field's JSON schema, each task message's role and text;
#   3. graph: rules over the typed AgentConfig (targets, names, reachability).
# Content issues never stop the graph checks; shape issues do, since the graph checks
# need the typed agent.
#

# `re` is the standard regular-expression module.
import re

# `collections` holds extra container types from the standard library.
from collections import Counter

# `dataclass` generates __init__, __eq__ and __repr__ from the annotated fields.
from dataclasses import dataclass

# `Callable[[A], R]` is the type of a function taking A and returning R.
# `Iterator[T]` is the type of a generator: a function that `yield`s values of T.
# `Iterable[T]` is anything a `for` loop can walk over: a list, a set, a generator.
# `Collection[T]` is anything with a size that supports `in`: a list, a set, a dict's keys.
from typing import Callable, Collection, Iterable, Iterator, Literal

from .schema import AgentConfig

# `Literal[...]` allows only these exact values; a type checker rejects any other string.
Severity = Literal["error", "warning"]

# The roles a task message can have: OpenAI refuses any other, and only when a call starts.
MESSAGE_ROLES = ("system", "developer", "user", "assistant")
# The keywords that make a field's JSON schema say what it accepts.
SCHEMA_KEYWORDS = ("type", "enum", "const", "anyOf", "oneOf")
JSON_TYPES = ("string", "number", "integer", "boolean", "object", "array", "null")


# `frozen=True` makes instances immutable, and therefore usable in sets and as dict keys.
@dataclass(frozen=True)
class Issue:
    """One problem in an agent, located at the node and function it concerns."""

    severity: Severity
    message: str
    # `str | None` means "a string, or None": None when the issue is not about one node.
    # A node with a blank name is reported by its name as stored, or "" when it has none,
    # so the editor can still find it.
    node: str | None = None
    # The edge function the issue is about, when it is about one edge: as stored, or ""
    # for an edge with no function.
    function: str | None = None


# A graph check reads a valid-shaped agent and yields the issues it finds.
# Checks that need more than the agent, such as the known tools, are called on their own.
GraphCheck = Callable[[AgentConfig], Iterator[Issue]]


def validate(data: dict, tool_names: Collection[str]) -> list[Issue]:
    """Return every issue in a raw agent dict; an empty list means it can run."""
    content_issues = check_content(data)
    # Graph checks run only when the shape stage finds nothing: from_dict needs a clean shape.
    shape_issues = check_shape(data)
    if shape_issues:
        return shape_issues + content_issues
    # The caller passes the names of the tools that exist.
    return content_issues + check_graph(AgentConfig.from_dict(data), tool_names)


def has_errors(issues: list[Issue]) -> bool:
    """Whether any issue blocks saving, calling or building."""
    # `any(x for x in ...)` is a generator expression: it stops at the first True.
    return any(i.severity == "error" for i in issues)


# ---- stage 1: shape ---------------------------------------------------------


def check_shape(data: dict) -> list[Issue]:
    """Missing required fields and wrong container types, as from_dict would hit them."""
    issues = [_missing(f"The agent has no '{key}'.") for key in ("name", "initial_node") if _blank(data.get(key))]

    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        issues.append(_missing("The agent has no 'nodes' list."))
        return issues

    # `enumerate(xs, start=1)` yields (position, item) pairs, counting from 1.
    for position, node in enumerate(nodes, start=1):
        if not isinstance(node, dict):
            issues.append(_missing(f"Node {position} is not an object."))
            continue
        name = node.get("name")
        # The name the editor knows this node by; a conditional expression reads `a if test else b`.
        ref = name if isinstance(name, str) else ""
        label = f"Node {position}" if _blank(name) else name
        if _blank(name):
            issues.append(_missing(f"Node {position} has no 'name'.", ref))
        if not isinstance(node.get("task_messages", []), list):
            issues.append(_missing(f"'{label}' has 'task_messages' that is not a list.", ref))
        issues.extend(_check_edges_shape(node.get("edges", []), label, ref))
        tools = node.get("tools", [])
        if not isinstance(tools, list) or not all(isinstance(x, str) for x in tools):
            issues.append(_missing(f"'{label}' has 'tools' that is not a list of names.", ref))
    return issues


def _check_edges_shape(edges: object, label: str, node: str | None) -> list[Issue]:
    """Shape issues in one node's edges; `label` names the node in messages."""
    if not isinstance(edges, list):
        return [_missing(f"'{label}' has 'edges' that is not a list.", node)]
    issues = []
    for position, edge in enumerate(edges, start=1):
        if not isinstance(edge, dict):
            issues.append(_missing(f"Edge {position} of '{label}' is not an object.", node))
            continue
        blank = _blank(edge.get("function"))
        edge_label = f"edge {position}" if blank else edge["function"]
        # Issues name the edge by its function as stored, or "" when it has none, as they
        # name a blank node; the editor finds the edge that way.
        stored = edge.get("function")
        function = stored if isinstance(stored, str) else ""
        for key in ("function", "description", "target"):
            if _blank(edge.get(key)):
                issues.append(_missing(f"'{edge_label}' in '{label}' has no '{key}'.", node, function))
        if not isinstance(edge.get("properties", {}), dict):
            issues.append(_missing(f"'{edge_label}' in '{label}' has 'properties' that is not an object.", node, function))
        if not isinstance(edge.get("required", []), list):
            issues.append(_missing(f"'{edge_label}' in '{label}' has 'required' that is not a list.", node, function))
    return issues


# ---- stage 2: content -------------------------------------------------------


def check_content(data: dict) -> list[Issue]:
    """Field schemas and task messages OpenAI would refuse, wherever their containers are sound.

    A container of the wrong type is a shape issue, so it is skipped here.
    """
    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        return []
    issues = []
    for position, node in enumerate(nodes, start=1):
        if not isinstance(node, dict):
            continue
        name = node.get("name")
        ref = name if isinstance(name, str) else ""
        label = f"Node {position}" if _blank(name) else name
        messages = node.get("task_messages", [])
        if isinstance(messages, list):
            issues.extend(_check_messages(messages, label, ref))
        edges = node.get("edges", [])
        if isinstance(edges, list):
            issues.extend(_check_field_schemas(edges, label, ref))
    return issues


def _check_messages(messages: list, label: str, node: str | None) -> list[Issue]:
    """Task messages that OpenAI would refuse: each needs a known `role` and a text `content`."""
    issues = []
    for position, message in enumerate(messages, start=1):
        if not isinstance(message, dict):
            issues.append(_missing(f"Task message {position} of '{label}' is not an object.", node))
            continue
        if message.get("role") not in MESSAGE_ROLES:
            roles = ", ".join(MESSAGE_ROLES)
            issues.append(_missing(f"Task message {position} of '{label}' needs a 'role': one of {roles}.", node))
        if not isinstance(message.get("content"), str):
            issues.append(_missing(f"Task message {position} of '{label}' needs its text in 'content'.", node))
    return issues


def _check_field_schemas(edges: list, label: str, node: str | None) -> list[Issue]:
    """Edge fields whose JSON schema OpenAI would refuse; named like the shape issues."""
    issues = []
    for position, edge in enumerate(edges, start=1):
        properties = edge.get("properties", {}) if isinstance(edge, dict) else None
        if not isinstance(properties, dict):
            continue
        stored = edge.get("function")
        function = stored if isinstance(stored, str) else ""
        edge_label = f"edge {position}" if _blank(stored) else stored
        # `.items()` yields (key, value) pairs.
        for field_name, schema in properties.items():
            problem = _schema_problem(schema)
            if problem:
                message = f"Field '{field_name}' of '{edge_label}' in '{label}' {problem}."
                issues.append(_missing(message, node, function))
    return issues


def _schema_problem(schema: object) -> str | None:
    """Why one field's JSON schema would be refused, or None when it looks usable.

    Not a full JSON Schema check: it catches the usual mistake, a bare type name such
    as `"string"` in place of `{"type": "string"}`.
    """
    if not isinstance(schema, dict):
        return 'is not a JSON schema object, such as {"type": "string"}'
    if not any(key in schema for key in SCHEMA_KEYWORDS):
        return "has no 'type' (or 'enum', 'const', 'anyOf', 'oneOf')"
    kind = schema.get("type")
    # A schema's type is one name, or a list of them; `isinstance(x, str)` is True for text.
    kinds = [kind] if isinstance(kind, str) else kind if isinstance(kind, list) else []
    if "type" in schema and (not kinds or any(k not in JSON_TYPES for k in kinds)):
        return f"has a 'type' that isn't one of {', '.join(JSON_TYPES)}"
    return None


def _blank(value: object) -> bool:
    """A required string field counts as missing when absent, not a string, or empty."""
    return not isinstance(value, str) or not value.strip()


def _missing(message: str, node: str | None = None, function: str | None = None) -> Issue:
    return Issue("error", message, node, function)


# ---- stage 3: graph ---------------------------------------------------------


def check_graph(config: AgentConfig, tool_names: Collection[str]) -> list[Issue]:
    """Run every graph check on a valid-shaped agent."""
    # A list comprehension with two `for` clauses reads left to right, like nested loops.
    issues = [issue for check in GRAPH_CHECKS for issue in check(config)]
    return issues + list(check_known_tools(config, tool_names))


def check_has_nodes(config: AgentConfig) -> Iterator[Issue]:
    """Error: the agent has no nodes."""
    if not config.nodes:
        # `yield` hands one value to the caller and pauses here until the next one is asked for.
        yield Issue("error", "The agent has no nodes.")


def check_initial_node(config: AgentConfig) -> Iterator[Issue]:
    """Error: initial_node names no node."""
    if config.nodes and config.initial_node not in _node_names(config):
        yield Issue("error", f"The start node '{config.initial_node}' does not exist.")


def check_unique_node_names(config: AgentConfig) -> Iterator[Issue]:
    """Error: two nodes share a name; the builder would silently keep only the last."""
    for name in _duplicates(n.name for n in config.nodes):
        yield Issue("error", f"More than one node is named '{name}'.", name)


def check_edge_targets(config: AgentConfig) -> Iterator[Issue]:
    """Error: an edge targets a node that does not exist."""
    names = _node_names(config)
    for node in config.nodes:
        for edge in node.edges:
            if edge.target not in names:
                yield Issue(
                    "error",
                    f"'{edge.function}' in '{node.name}' goes to '{edge.target}', which does not exist.",
                    node.name,
                    edge.function,
                )


def check_unique_functions(config: AgentConfig) -> Iterator[Issue]:
    """Error: two functions in one node (edges and tools) share a name, so the LLM cannot tell them apart."""
    for node in config.nodes:
        # `[*a, *b]` unpacks both into one new list.
        for function in _duplicates([*(e.function for e in node.edges), *node.tools]):
            yield Issue("error", f"'{node.name}' has more than one '{function}'.", node.name, function)


def check_known_tools(config: AgentConfig, tool_names: Collection[str]) -> Iterator[Issue]:
    """Error: a node lists a tool that does not exist."""
    for node in config.nodes:
        for name in node.tools:
            if name not in tool_names:
                yield Issue("error", f"'{node.name}' uses the tool '{name}', which does not exist.", node.name, name)


def check_function_names(config: AgentConfig) -> Iterator[Issue]:
    """Error: a function name OpenAI rejects (allowed: ^[a-zA-Z0-9_-]{1,64}$)."""
    for node in config.nodes:
        for edge in node.edges:
            # `re.fullmatch` succeeds only when the pattern matches the whole string.
            if not re.fullmatch(FUNCTION_NAME, edge.function):
                yield Issue(
                    "error",
                    f"'{edge.function}' in '{node.name}' is not a valid function name: "
                    "use only letters, digits, '_' and '-', at most 64 characters.",
                    node.name,
                    edge.function,
                )


def check_required_fields(config: AgentConfig) -> Iterator[Issue]:
    """Error: an edge's `required` names a field missing from its `properties`."""
    for node in config.nodes:
        for edge in node.edges:
            for field_name in edge.required:
                if field_name not in edge.properties:
                    yield Issue(
                        "error",
                        f"'{edge.function}' in '{node.name}' requires '{field_name}', which is not one of its fields.",
                        node.name,
                        edge.function,
                    )


def check_dead_ends(config: AgentConfig) -> Iterator[Issue]:
    """Error: a node with no edges that does not end the call."""
    for node in config.nodes:
        if not node.edges and not node.end:
            yield Issue("error", f"'{node.name}' has no way out and does not end the call.", node.name)


def check_reachable_nodes(config: AgentConfig) -> Iterator[Issue]:
    """Warning: a node that no path from initial_node reaches."""
    if config.initial_node not in _node_names(config):
        return
    reachable = _reachable(config)
    for node in config.nodes:
        if node.name not in reachable:
            yield Issue("warning", f"'{node.name}' can never be reached from the start node.", node.name)


def check_reachable_end(config: AgentConfig) -> Iterator[Issue]:
    """Warning: no node with end=true is reachable, so the call never ends by itself."""
    if config.initial_node not in _node_names(config):
        return
    reachable = _reachable(config)
    if not any(n.end and n.name in reachable for n in config.nodes):
        yield Issue("warning", "No node that ends the call can be reached, so the call never ends by itself.")


# Function names that OpenAI accepts for tools.
FUNCTION_NAME = r"[a-zA-Z0-9_-]{1,64}"


def _node_names(config: AgentConfig) -> set[str]:
    # `{x for x in ...}` is a set comprehension: like a list comprehension, without duplicates.
    return {n.name for n in config.nodes}


def _duplicates(names: Iterable[str]) -> list[str]:
    """The names that appear more than once, each listed once, in first-seen order."""
    # `Counter` counts how many times each value appears; it keeps first-seen order.
    return [name for name, count in Counter(names).items() if count > 1]


def _reachable(config: AgentConfig) -> set[str]:
    """Names of the nodes reachable from initial_node by following edges."""
    targets = {n.name: [e.target for e in n.edges] for n in config.nodes}
    seen = {config.initial_node}
    pending = [config.initial_node]
    while pending:
        for target in targets.get(pending.pop(), []):
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return seen


# Order sets the order of issues in the list: errors about structure first.
GRAPH_CHECKS: list[GraphCheck] = [
    check_has_nodes,
    check_initial_node,
    check_unique_node_names,
    check_edge_targets,
    check_unique_functions,
    check_function_names,
    check_required_fields,
    check_dead_ends,
    check_reachable_nodes,
    check_reachable_end,
]
