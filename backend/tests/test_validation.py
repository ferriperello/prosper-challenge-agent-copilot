#
# Tests for agent validation and for the builder refusing agents with errors.
# Run from backend/ with `uv run pytest`: uv runs pytest inside the project's
# virtual environment, and pytest collects every `test_*` function in `tests/`.
#
# Each test starts from the example scheduler agent and breaks one thing.
#

# `copy.deepcopy` copies a dict and everything inside it, so a test can change
# its copy without touching the shared example.
import copy
import json
from datetime import date
from pathlib import Path

import pytest

from agent_builder import AgentBuilder, InvalidAgentError, Issue, has_errors, validate
from tools.scheduling import SlotCalendar, scheduling_tools

EXAMPLE = json.loads((Path(__file__).parent.parent / "example_flow.json").read_text())

# The real scheduling tools, over a week starting on Monday, December 28, 2026.
TOOLS = scheduling_tools(SlotCalendar.week_from(date(2026, 12, 28)))


# A `@pytest.fixture` is a value pytest builds and passes to any test that names it
# as a parameter. This one gives each test its own copy of the example agent.
@pytest.fixture
def agent() -> dict:
    return copy.deepcopy(EXAMPLE)


def node(agent: dict, name: str) -> dict:
    return next(n for n in agent["nodes"] if n["name"] == name)


def test_example_agent_has_no_issues(agent):
    assert validate(agent, TOOLS.keys()) == []


# ---- shape ------------------------------------------------------------------


def test_missing_agent_field(agent):
    del agent["initial_node"]
    assert validate(agent, TOOLS.keys()) == [Issue("error", "The agent has no 'initial_node'.")]


def test_missing_nodes_list(agent):
    agent["nodes"] = None
    assert validate(agent, TOOLS.keys()) == [Issue("error", "The agent has no 'nodes' list.")]


def test_node_without_name(agent):
    # The issue names the node as "", so the editor can find the unnamed node.
    del agent["nodes"][1]["name"]
    assert validate(agent, TOOLS.keys()) == [Issue("error", "Node 2 has no 'name'.", "")]


def test_node_with_blank_name_keeps_its_name(agent):
    agent["nodes"][1]["name"] = "  "
    assert validate(agent, TOOLS.keys()) == [Issue("error", "Node 2 has no 'name'.", "  ")]


def test_edge_without_function(agent):
    # The issue names the edge's function as "", as the editor names such an edge.
    del node(agent, "greeting")["edges"][0]["function"]
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "'edge 1' in 'greeting' has no 'function'.", "greeting", "")
    ]


def test_edge_without_target(agent):
    # An empty target is how the editor stores an edge whose target isn't chosen yet.
    node(agent, "greeting")["edges"][0]["target"] = ""
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "'choose_intent' in 'greeting' has no 'target'.", "greeting", "choose_intent")
    ]


def test_edge_with_properties_not_an_object(agent):
    node(agent, "offer_times")["edges"][0]["properties"] = ["slot"]
    assert validate(agent, TOOLS.keys()) == [
        Issue(
            "error",
            "'select_time' in 'offer_times' has 'properties' that is not an object.",
            "offer_times",
            "select_time",
        )
    ]


def test_a_field_given_as_a_bare_type_name(agent):
    node(agent, "offer_times")["edges"][0]["properties"]["slot"] = "string"
    (issue,) = validate(agent, TOOLS.keys())
    assert (issue.severity, issue.node, issue.function) == ("error", "offer_times", "select_time")
    assert issue.message.startswith("Field 'slot' of 'select_time' in 'offer_times' is not a JSON schema object")


def test_a_field_schema_with_an_unknown_type(agent):
    node(agent, "offer_times")["edges"][0]["properties"]["slot"] = {"type": "text"}
    (issue,) = validate(agent, TOOLS.keys())
    assert "has a 'type' that isn't one of string" in issue.message


def test_a_field_schema_that_says_nothing(agent):
    node(agent, "offer_times")["edges"][0]["properties"]["slot"] = {"description": "The chosen slot."}
    (issue,) = validate(agent, TOOLS.keys())
    assert "has no 'type'" in issue.message


def test_field_schemas_with_enum_or_several_types_pass(agent):
    fields = node(agent, "offer_times")["edges"][0]["properties"]
    fields["slot"] = {"enum": ["monday-9", "monday-10"]}
    fields["note"] = {"type": ["string", "null"]}
    assert validate(agent, TOOLS.keys()) == []


def test_task_message_without_a_known_role_or_text(agent):
    node(agent, "confirm")["task_messages"] = [{"role": "bot", "content": "Say goodbye."}, {"role": "developer"}]
    assert validate(agent, TOOLS.keys()) == [
        Issue(
            "error",
            "Task message 1 of 'confirm' needs a 'role': one of system, developer, user, assistant.",
            "confirm",
        ),
        Issue("error", "Task message 2 of 'confirm' needs its text in 'content'.", "confirm"),
    ]


def test_task_messages_not_a_list(agent):
    node(agent, "confirm")["task_messages"] = "Say goodbye."
    assert validate(agent, TOOLS.keys()) == [Issue("error", "'confirm' has 'task_messages' that is not a list.", "confirm")]


def test_shape_issues_hide_graph_issues(agent):
    del agent["name"]
    node(agent, "confirm")["end"] = False  # a dead end, a graph issue
    assert validate(agent, TOOLS.keys()) == [Issue("error", "The agent has no 'name'.")]


def test_a_bad_field_schema_doesnt_hide_graph_issues(agent):
    node(agent, "offer_times")["edges"][0]["properties"]["slot"] = "string"
    node(agent, "greeting")["edges"][0]["target"] = "reschedule"  # no such node
    messages = [issue.message for issue in validate(agent, TOOLS.keys())]
    assert any(m.startswith("Field 'slot' of 'select_time' in 'offer_times'") for m in messages)
    assert any("goes to 'reschedule', which does not exist." in m for m in messages)


def test_shape_issues_come_with_the_content_issues_but_not_the_graph_ones(agent):
    del agent["name"]
    node(agent, "confirm")["task_messages"] = [{"role": "bot", "content": "Say goodbye."}]
    node(agent, "confirm")["end"] = False  # a dead end, a graph issue
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "The agent has no 'name'."),
        Issue(
            "error",
            "Task message 1 of 'confirm' needs a 'role': one of system, developer, user, assistant.",
            "confirm",
        ),
    ]


def test_a_broken_container_is_reported_once(agent):
    # Not an object, so its fields aren't checked one by one: the shape issue says it all.
    node(agent, "offer_times")["edges"][0]["properties"] = ["slot"]
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "'select_time' in 'offer_times' has 'properties' that is not an object.", "offer_times", "select_time")
    ]


# ---- graph errors -----------------------------------------------------------


def test_no_nodes(agent):
    agent["nodes"] = []
    assert validate(agent, TOOLS.keys()) == [Issue("error", "The agent has no nodes.")]


def test_unknown_initial_node(agent):
    agent["initial_node"] = "welcome"
    assert validate(agent, TOOLS.keys()) == [Issue("error", "The start node 'welcome' does not exist.")]


def test_duplicate_node_name(agent):
    agent["nodes"].append(copy.deepcopy(node(agent, "confirm")))
    assert validate(agent, TOOLS.keys()) == [Issue("error", "More than one node is named 'confirm'.", "confirm")]


def test_unknown_edge_target(agent):
    node(agent, "offer_times")["edges"][0]["target"] = "confirmation"
    issues = validate(agent, TOOLS.keys())
    assert issues[0] == Issue(
        "error",
        "'select_time' in 'offer_times' goes to 'confirmation', which does not exist.",
        "offer_times",
        "select_time",
    )


def test_duplicate_function_in_node(agent):
    greeting = node(agent, "greeting")
    greeting["edges"].append(copy.deepcopy(greeting["edges"][0]))
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "'greeting' has more than one 'choose_intent'.", "greeting", "choose_intent")
    ]


# `@pytest.mark.parametrize` runs the test once per value in the list.
@pytest.mark.parametrize("function", ["choose intent", "elige_intención", "x" * 65])
def test_invalid_function_name(agent, function):
    node(agent, "greeting")["edges"][0]["function"] = function
    issues = validate(agent, TOOLS.keys())
    assert [i.function for i in issues] == [function]
    assert "is not a valid function name" in issues[0].message


def test_required_field_not_in_properties(agent):
    node(agent, "collect_details")["edges"][0]["required"].append("date_of_birth")
    assert validate(agent, TOOLS.keys()) == [
        Issue(
            "error",
            "'record_details' in 'collect_details' requires 'date_of_birth', which is not one of its fields.",
            "collect_details",
            "record_details",
        )
    ]


def test_dead_end(agent):
    node(agent, "confirm")["end"] = False
    issues = validate(agent, TOOLS.keys())
    assert Issue("error", "'confirm' has no way out and does not end the call.", "confirm") in issues


# ---- graph warnings ---------------------------------------------------------


def test_unreachable_node(agent):
    agent["nodes"].append(
        {"name": "transfer_to_staff", "task_messages": [], "end": True}
    )
    assert validate(agent, TOOLS.keys()) == [
        Issue("warning", "'transfer_to_staff' can never be reached from the start node.", "transfer_to_staff")
    ]


def test_no_reachable_end(agent):
    # offer_times loops back to collect_details, so confirm, the only end, is cut off.
    node(agent, "offer_times")["edges"][0]["target"] = "collect_details"
    assert validate(agent, TOOLS.keys()) == [
        Issue("warning", "'confirm' can never be reached from the start node.", "confirm"),
        Issue("warning", "No node that ends the call can be reached, so the call never ends by itself."),
    ]


def test_warnings_alone_do_not_block(agent):
    agent["nodes"].append({"name": "transfer_to_staff", "end": True})
    assert not has_errors(validate(agent, TOOLS.keys()))
    AgentBuilder.from_dict(agent, TOOLS)


# ---- builder ----------------------------------------------------------------


def test_builder_builds_example(agent):
    assert AgentBuilder.from_dict(agent, TOOLS).config.name == "Prosper Scheduler"


def test_builder_refuses_graph_errors_with_every_issue(agent):
    node(agent, "confirm")["end"] = False
    agent["initial_node"] = "welcome"
    # `pytest.raises` passes only if the block inside the `with` raises that exception.
    with pytest.raises(InvalidAgentError) as caught:
        AgentBuilder.from_dict(agent, TOOLS)
    assert [i.message for i in caught.value.issues if i.severity == "error"] == [
        "The start node 'welcome' does not exist.",
        "'confirm' has no way out and does not end the call.",
    ]


def test_builder_refuses_missing_field_without_key_error(agent):
    del node(agent, "greeting")["edges"][0]["description"]
    with pytest.raises(InvalidAgentError):
        AgentBuilder.from_dict(agent, TOOLS)


def test_builder_refuses_a_bad_field_schema(agent):
    node(agent, "offer_times")["edges"][0]["properties"]["slot"] = "string"
    with pytest.raises(InvalidAgentError):
        AgentBuilder.from_dict(agent, TOOLS)


def test_invalid_agent_error_is_a_value_error(agent):
    agent["nodes"] = []
    with pytest.raises(ValueError):
        AgentBuilder.from_dict(agent, TOOLS)


# ---- tools ------------------------------------------------------------------


def test_tools_not_a_list_of_names(agent):
    node(agent, "offer_times")["tools"] = "check_availability"
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "'offer_times' has 'tools' that is not a list of names.", "offer_times")
    ]


def test_unknown_tool(agent):
    node(agent, "offer_times")["tools"].append("cancel_appointment")
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "'offer_times' uses the tool 'cancel_appointment', which does not exist.", "offer_times", "cancel_appointment")
    ]


def test_tool_named_like_an_edge(agent):
    node(agent, "offer_times")["edges"][0]["function"] = "book_slot"
    assert validate(agent, TOOLS.keys()) == [
        Issue("error", "'offer_times' has more than one 'book_slot'.", "offer_times", "book_slot")
    ]


def test_builder_refuses_unknown_tool(agent):
    with pytest.raises(InvalidAgentError):
        AgentBuilder.from_dict(agent, {})
