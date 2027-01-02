#
# Tests for the Copilot's edits, its proposal and the graph diff, on the
# seeded scheduler.
#

import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from agent_builder import AgentGraph
from copilot import Edit, EditError, Proposal, ProposalHasErrors, Renames, apply, diff
from copilot.conversation import Conversation

SCHEDULER = json.loads((Path(__file__).parent.parent / "example_flow.json").read_text())
TOOL_NAMES = {"check_availability", "book_slot", "find_booking", "cancel_booking"}
# Parses a tool call's arguments into the right edit model, picked by `op`.
EDIT = TypeAdapter(Edit)

# The seeded offer_times sentence about booking. The agent books and never moves on to
# confirm; the fix adds a sentence after it telling the agent to call select_time.
BOOK_SENTENCE = "When they choose one, book it with book_slot, using the slot's id and the caller's full name."
MOVE_ON = " After book_slot confirms the booking, call select_time with the booked slot to move on."


def scheduler() -> AgentGraph:
    return AgentGraph.model_validate(SCHEDULER)


def edit(start: AgentGraph, **arguments) -> AgentGraph:
    return apply(start, EDIT.validate_python(arguments))


def node(graph: AgentGraph, name: str):
    return next(n for n in graph.nodes if n.name == name)


def prompt(graph: AgentGraph, name: str) -> str:
    return node(graph, name).task_messages[0]["content"]


# ---- edits ----------------------------------------------------------------------


def test_an_edit_leaves_the_original_graph_alone():
    graph = scheduler()
    edit(graph, op="update_node", node="greeting", end=True)
    assert node(graph, "greeting").end is False


def test_write_graph_keeps_the_voice_and_model_unless_given():
    graph = scheduler()
    written = edit(graph, op="write_graph", graph={"name": "Front desk", "initial_node": "a", "nodes": [{"name": "a"}]})
    assert (written.name, written.voice_id, written.model) == ("Front desk", graph.voice_id, graph.model)

    other = edit(graph, op="write_graph", graph={"name": "Front desk", "model": "gpt-5.4", "nodes": []})
    assert other.model == "gpt-5.4"


def test_add_node_appends_a_typed_node():
    graph = edit(
        scheduler(),
        op="add_node",
        node={
            "name": "cancel",
            "task_messages": [{"content": "Find the caller's booking with find_booking."}],
            "tools": ["find_booking", "cancel_booking"],
        },
    )
    added = node(graph, "cancel")
    assert added.task_messages == [{"role": "developer", "content": "Find the caller's booking with find_booking."}]
    assert added.tools == ["find_booking", "cancel_booking"]


def test_add_node_refuses_a_name_already_used():
    with pytest.raises(EditError, match="already exists"):
        edit(scheduler(), op="add_node", node={"name": "confirm", "task_messages": []})


def test_an_unknown_node_lists_the_nodes_there_are():
    with pytest.raises(EditError, match="no node named 'billing'.*'greeting', 'collect_details'"):
        edit(scheduler(), op="remove_node", node="billing")


def test_rename_follows_into_edge_targets_and_the_initial_node():
    graph = edit(scheduler(), op="update_node", node="greeting", name="welcome")
    assert graph.initial_node == "welcome"

    graph = edit(scheduler(), op="update_node", node="offer_times", name="pick_time")
    assert node(graph, "collect_details").edges[0].target == "pick_time"
    # Untouched nodes keep their content.
    assert node(graph, "confirm") == node(scheduler(), "confirm")


def test_rename_leaves_references_when_another_node_shares_the_old_name():
    # Only a graph written whole can repeat a name; edits refuse it.
    data = json.loads(json.dumps(SCHEDULER))
    data["nodes"].append({"name": "offer_times", "task_messages": []})
    graph = edit(AgentGraph.model_validate(data), op="update_node", node="offer_times", name="pick_time")
    assert node(graph, "collect_details").edges[0].target == "offer_times"


def test_rename_refuses_a_name_already_used():
    with pytest.raises(EditError, match="already exists"):
        edit(scheduler(), op="update_node", node="greeting", name="confirm")


def test_remove_node_takes_the_edges_into_it():
    graph = edit(scheduler(), op="remove_node", node="confirm")
    assert [n.name for n in graph.nodes] == ["greeting", "collect_details", "offer_times"]
    assert node(graph, "offer_times").edges == []


def test_add_edge_to_a_node_not_added_yet_applies():
    graph = edit(
        scheduler(),
        op="add_edge",
        node="greeting",
        edge={"function": "start_cancel", "description": "The caller wants to cancel.", "target": "cancel"},
    )
    assert [e.function for e in node(graph, "greeting").edges] == ["choose_intent", "start_cancel"]


def test_add_edge_refuses_a_function_the_node_has_as_a_tool():
    with pytest.raises(EditError, match="already has a function named 'book_slot'"):
        edit(
            scheduler(),
            op="add_edge",
            node="offer_times",
            edge={"function": "book_slot", "description": "Booked.", "target": "confirm"},
        )


def test_update_edge_renames_and_changes_its_condition():
    graph = edit(
        scheduler(),
        op="update_edge",
        node="offer_times",
        function="select_time",
        rename="booked",
        description="Call right after book_slot returns booked.",
    )
    changed = node(graph, "offer_times").edges[0]
    assert (changed.function, changed.description, changed.target) == (
        "booked",
        "Call right after book_slot returns booked.",
        "confirm",
    )


def test_update_and_remove_an_unknown_edge_fail():
    with pytest.raises(EditError, match="no edge 'go_back'.*'select_time'"):
        edit(scheduler(), op="update_edge", node="offer_times", function="go_back", description="x")
    with pytest.raises(EditError, match="no edge"):
        edit(scheduler(), op="remove_edge", node="confirm", function="select_time")


def test_remove_edge():
    graph = edit(scheduler(), op="remove_edge", node="offer_times", function="select_time")
    assert node(graph, "offer_times").edges == []


def test_update_agent_changes_only_the_fields_given():
    graph = edit(scheduler(), op="update_agent", persona="You are brief.")
    assert (graph.persona, graph.name) == ("You are brief.", scheduler().name)


def test_an_unknown_edit_or_field_is_refused_by_name():
    with pytest.raises(ValidationError, match="rename_everything"):
        EDIT.validate_python({"op": "rename_everything"})
    with pytest.raises(ValidationError, match="prompt"):
        EDIT.validate_python({"op": "update_node", "node": "greeting", "prompt": "Hello."})


# ---- edit_text --------------------------------------------------------------------


def test_edit_text_replaces_a_passage_that_appears_once():
    graph = edit(scheduler(), op="edit_text", node="offer_times", old=BOOK_SENTENCE, new=BOOK_SENTENCE + MOVE_ON)
    assert prompt(graph, "offer_times").endswith(BOOK_SENTENCE + MOVE_ON + " If the slot is no longer free, apologise and offer two other free slots.")


def test_edit_text_searches_edge_conditions_and_their_fields():
    graph = edit(scheduler(), op="edit_text", node="offer_times", old="The id of the booked slot.", new="The booked slot's id.")
    assert node(graph, "offer_times").edges[0].properties["slot"]["description"] == "The booked slot's id."


def test_edit_text_without_a_node_edits_the_persona():
    graph = edit(scheduler(), op="edit_text", old="healthcare clinic", new="dental clinic")
    assert "dental clinic" in graph.persona


def test_edit_text_that_is_not_there_fails():
    with pytest.raises(EditError, match="not found in 'greeting'"):
        edit(scheduler(), op="edit_text", node="greeting", old=BOOK_SENTENCE, new="")


def test_edit_text_found_several_times_names_each_place():
    with pytest.raises(EditError, match="appears 2 times in 'offer_times': task message 1, the condition of 'select_time'"):
        edit(scheduler(), op="edit_text", node="offer_times", old="book_slot", new="reserve_slot")
    with pytest.raises(EditError, match=r"appears 2 times in 'offer_times': task message 1 \(2 times\)\."):
        edit(scheduler(), op="edit_text", node="offer_times", old="the caller", new="the patient")


# ---- a node with two task messages -------------------------------------------------

RULE = "Never give medical advice; if asked, suggest they speak to a clinician."


def two_messages() -> AgentGraph:
    return edit(
        scheduler(),
        op="update_node",
        node="offer_times",
        task_messages=[{"content": prompt(scheduler(), "offer_times")}, {"role": "system", "content": RULE}],
    )


def test_update_node_replaces_every_task_message():
    graph = two_messages()
    assert node(graph, "offer_times").task_messages[1] == {"role": "system", "content": RULE}


def test_edit_text_reaches_the_second_task_message():
    graph = edit(two_messages(), op="edit_text", node="offer_times", old="a clinician", new="their doctor")
    messages = node(graph, "offer_times").task_messages
    assert messages[0]["content"] == prompt(scheduler(), "offer_times")
    assert messages[1]["content"].endswith("speak to their doctor.")


def test_diff_shows_the_task_messages_changed():
    changes = diff(scheduler(), two_messages())
    assert [(c.node, c.change, [f.field for f in c.fields]) for c in changes.nodes] == [
        ("offer_times", "changed", ["task_messages"])
    ]


# ---- the proposal -----------------------------------------------------------------


def test_an_edit_returns_the_issues_after_it():
    proposal = Proposal.from_draft(scheduler())
    issues = proposal.edit(EDIT.validate_python({"op": "remove_node", "node": "confirm"}), TOOL_NAMES)
    assert any(i.severity == "error" and i.node == "offer_times" for i in issues)


def test_a_refused_edit_leaves_the_proposal_unchanged():
    proposal = Proposal.from_draft(scheduler())
    before = proposal.graph
    with pytest.raises(EditError):
        proposal.edit(EDIT.validate_python({"op": "remove_node", "node": "billing"}), TOOL_NAMES)
    assert proposal.graph is before


def test_the_move_on_to_confirm_fix_is_one_changed_field():
    proposal = Proposal.from_draft(scheduler())
    issues = proposal.edit(
        EDIT.validate_python(
            {"op": "edit_text", "node": "offer_times", "old": BOOK_SENTENCE, "new": BOOK_SENTENCE + MOVE_ON}
        ),
        TOOL_NAMES,
    )
    assert [i for i in issues if i.severity == "error"] == []
    changes = proposal.diff()
    assert changes.agent == [] and changes.edges == []
    assert [(c.node, c.change, [f.field for f in c.fields]) for c in changes.nodes] == [
        ("offer_times", "changed", ["task_messages"])
    ]


def test_moving_cards_keeps_the_results_and_an_edit_drops_them():
    proposal = Proposal.from_draft(scheduler())
    proposal.record_results([{"id": "booking", "score": "3/3", "passed": True}], run_id="2026-12-31T10-00-00-000000-ab12")
    proposal.move_cards({"greeting": {"x": 320, "y": 0}})
    assert proposal.results["booking"]["run_id"] == "2026-12-31T10-00-00-000000-ab12"

    proposal.edit(EDIT.validate_python({"op": "update_agent", "persona": "You are brief."}), TOOL_NAMES)
    assert proposal.results == {}
    assert proposal.layout == {"greeting": {"x": 320, "y": 0}}


def test_mark_ready_refuses_a_graph_with_errors():
    proposal = Proposal.from_draft(scheduler())
    proposal.edit(EDIT.validate_python({"op": "remove_node", "node": "confirm"}), TOOL_NAMES)
    with pytest.raises(ProposalHasErrors) as refused:
        proposal.mark_ready("Removes confirm.", [], TOOL_NAMES)
    assert refused.value.issues and proposal.summary is None


def test_a_conversation_opens_its_proposal_once():
    conversation = Conversation(id="c", agent_id="scheduler", started_at="2026-12-31T10:00:00Z")
    first = conversation.open_proposal(scheduler())
    first.move_cards({"greeting": {"x": 0, "y": 0}})
    assert conversation.open_proposal(AgentGraph()) is first


# ---- renames and the diff ----------------------------------------------------------


def apply_all(proposal: Proposal, *edits: dict) -> Proposal:
    for arguments in edits:
        proposal.edit(EDIT.validate_python(arguments), TOOL_NAMES)
    return proposal


def test_the_diff_of_an_unchanged_graph_is_empty():
    assert diff(scheduler(), scheduler()).model_dump() == {"agent": [], "nodes": [], "edges": []}


def test_a_renamed_node_is_one_change_and_its_edges_are_unchanged():
    proposal = apply_all(Proposal.from_draft(scheduler()), {"op": "update_node", "node": "offer_times", "name": "pick_time"})
    changes = proposal.diff()
    assert [(c.node, c.change, c.renamed_from, c.fields) for c in changes.nodes] == [
        ("pick_time", "changed", "offer_times", [])
    ]
    assert changes.edges == [] and changes.agent == []


def test_renaming_the_initial_node_leaves_the_agent_unchanged():
    proposal = apply_all(Proposal.from_draft(scheduler()), {"op": "update_node", "node": "greeting", "name": "welcome"})
    assert proposal.diff().agent == []


def test_a_chain_of_renames_is_one_rename():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_node", "node": "offer_times", "name": "pick_time"},
        {"op": "update_node", "node": "pick_time", "name": "choose_time"},
    )
    assert proposal.renames.nodes == {"choose_time": "offer_times"}
    assert [(c.node, c.renamed_from) for c in proposal.diff().nodes] == [("choose_time", "offer_times")]


def test_renaming_back_is_no_change():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_node", "node": "offer_times", "name": "pick_time"},
        {"op": "update_node", "node": "pick_time", "name": "offer_times"},
    )
    assert proposal.renames.nodes == {}
    assert proposal.diff().nodes == []


def test_a_renamed_then_removed_node_is_removed():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_node", "node": "confirm", "name": "wrap_up"},
        {"op": "remove_node", "node": "wrap_up"},
    )
    changes = proposal.diff()
    assert [(c.node, c.change) for c in changes.nodes] == [("confirm", "removed")]
    assert [(c.node, c.function, c.change) for c in changes.edges] == [("offer_times", "select_time", "removed")]


def test_a_new_node_with_a_renamed_nodes_old_name_is_added():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_node", "node": "confirm", "name": "wrap_up"},
        {"op": "add_node", "node": {"name": "confirm", "task_messages": [{"content": "Read the booking back."}]}},
        {"op": "update_edge", "node": "offer_times", "function": "select_time", "target": "confirm"},
    )
    changes = proposal.diff()
    assert [(c.node, c.change, c.renamed_from) for c in changes.nodes] == [
        ("wrap_up", "changed", "confirm"),
        ("confirm", "added", None),
    ]
    # The edge now points at the new node, not at the one it meant before.
    assert [(c.function, [(f.field, f.before, f.after) for f in c.fields]) for c in changes.edges] == [
        ("select_time", [("target", "confirm", "confirm")])
    ]


def test_a_renamed_edge_is_one_change_with_its_other_fields():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_edge", "node": "offer_times", "function": "select_time", "rename": "booked", "description": "Booked."},
    )
    changes = proposal.diff()
    assert [(c.node, c.function, c.renamed_from, [f.field for f in c.fields]) for c in changes.edges] == [
        ("offer_times", "booked", "select_time", ["description"])
    ]


def test_an_edge_rename_moves_with_its_node():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_edge", "node": "offer_times", "function": "select_time", "rename": "booked"},
        {"op": "update_node", "node": "offer_times", "name": "pick_time"},
    )
    assert proposal.renames.edges == {"pick_time": {"booked": "select_time"}}
    assert [(c.node, c.function, c.renamed_from) for c in proposal.diff().edges] == [("pick_time", "booked", "select_time")]


def test_write_graph_forgets_the_renames():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_node", "node": "confirm", "name": "wrap_up"},
        {"op": "write_graph", "graph": SCHEDULER},
    )
    assert proposal.renames == Renames()


def test_added_and_removed_edges_and_agent_fields():
    proposal = apply_all(
        Proposal.from_draft(scheduler()),
        {"op": "update_agent", "name": "Prosper Front Desk"},
        {"op": "add_edge", "node": "greeting", "edge": {"function": "start_cancel", "description": "Cancel.", "target": "confirm"}},
        {"op": "remove_edge", "node": "offer_times", "function": "select_time"},
    )
    changes = proposal.diff()
    assert [(f.field, f.before, f.after) for f in changes.agent] == [("name", "Prosper Scheduler", "Prosper Front Desk")]
    assert [(c.node, c.function, c.change) for c in changes.edges] == [
        ("greeting", "start_cancel", "added"),
        ("offer_times", "select_time", "removed"),
    ]
