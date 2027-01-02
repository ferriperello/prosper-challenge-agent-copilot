#
# Tests for the JSON file storage: agents, drafts, versions, layout, calls,
# scenarios and their runs.
# Each test gets its own empty folder from pytest's built-in `tmp_path` fixture.
#

import json
from datetime import date
from pathlib import Path

import pytest

from agent_builder import AgentBuilder
from agent_builder.validation import validate
from storage import (
    AgentStore,
    CallLog,
    ScenarioStore,
    UnknownAgentError,
    UnknownRunError,
    UnknownScenarioError,
    UnknownVersionError,
    seed_if_empty,
)
from storage.files import write_json
from tools.scheduling import SlotCalendar, scheduling_tools

BACKEND = Path(__file__).parent.parent
EXAMPLE = json.loads((BACKEND / "example_flow.json").read_text())


@pytest.fixture
def store(tmp_path) -> AgentStore:
    return AgentStore(tmp_path)


@pytest.fixture
def scheduler(store) -> str:
    return store.create_agent("Prosper Scheduler", EXAMPLE)


# ---- agents -----------------------------------------------------------------


def test_create_agent_uses_a_slug_of_the_name(store, scheduler):
    assert scheduler == "prosper-scheduler"
    assert store.list_agents() == ["prosper-scheduler"]
    assert store.get_draft(scheduler) == EXAMPLE


def test_same_name_gets_a_numbered_id(store, scheduler):
    assert store.create_agent("Prosper Scheduler", EXAMPLE) == "prosper-scheduler-2"
    assert store.create_agent("Prosper Scheduler", EXAMPLE) == "prosper-scheduler-3"


def test_accents_and_symbols_are_dropped_from_the_id(store):
    assert store.create_agent("Clínica Sant Joan — Reprogramació", EXAMPLE) == "clinica-sant-joan-reprogramacio"


def test_a_name_with_no_letters_gets_a_generic_id(store):
    assert store.create_agent("¿¿??", EXAMPLE) == "agent"


def test_unknown_agent(store):
    with pytest.raises(UnknownAgentError):
        store.get_draft("dermatology-intake")


def test_an_id_cannot_leave_the_agents_folder(store, scheduler):
    with pytest.raises(UnknownAgentError):
        store.get_draft("../agents/prosper-scheduler")


def test_draft_is_stored_even_when_invalid(store, scheduler):
    broken = {"name": "Prosper Scheduler", "nodes": [{"name": "greeting", "edges": [{"function": "choose_intent"}]}]}
    store.save_draft(scheduler, broken)
    assert store.get_draft(scheduler) == broken


# ---- versions ---------------------------------------------------------------


def test_versions_number_from_one(store, scheduler):
    assert store.list_versions(scheduler) == []
    assert store.save_version(scheduler) == 1
    assert store.save_version(scheduler) == 2
    assert store.list_versions(scheduler) == [1, 2]


def test_a_version_does_not_change_when_the_draft_does(store, scheduler):
    store.save_version(scheduler)
    edited = {**EXAMPLE, "persona": "You are a brisk receptionist."}
    store.save_draft(scheduler, edited)
    assert store.get_version(scheduler, 1) == EXAMPLE
    assert store.get_draft(scheduler) == edited


def test_unknown_version(store, scheduler):
    with pytest.raises(UnknownVersionError):
        store.get_version(scheduler, 1)


# ---- layout -----------------------------------------------------------------


def test_layout_is_empty_until_saved(store, scheduler):
    assert store.get_layout(scheduler) == {}


def test_layout_is_kept_out_of_versions(store, scheduler):
    store.save_layout(scheduler, {"greeting": {"x": 0, "y": 0}, "__start": {"x": 0, "y": -120}})
    store.save_version(scheduler)
    assert store.get_layout(scheduler)["__start"] == {"x": 0, "y": -120}
    assert "layout" not in store.get_version(scheduler, 1)


# ---- writes -----------------------------------------------------------------


def test_writes_leave_no_temporary_files(store, scheduler):
    store.save_draft(scheduler, EXAMPLE)
    store.save_layout(scheduler, {"greeting": {"x": 0, "y": 0}})
    store.save_version(scheduler)
    leftovers = [p for p in (store._agents / scheduler).rglob("*") if p.name.endswith(".tmp")]
    assert leftovers == []


# ---- calls ------------------------------------------------------------------


def test_calls_are_listed_oldest_first_with_their_ids(tmp_path, store, scheduler):
    calls = CallLog(tmp_path)
    first = calls.record(scheduler, {"target": "draft", "nodes": ["greeting", "collect_details"]})
    second = calls.record(scheduler, {"target": "latest", "version": 1, "nodes": ["greeting"]})
    assert [c["id"] for c in calls.list_calls(scheduler)] == [first, second]
    assert calls.list_calls(scheduler)[1]["version"] == 1


def test_no_calls_yet(tmp_path, scheduler):
    assert CallLog(tmp_path).list_calls(scheduler) == []


def test_a_call_needs_an_existing_agent(tmp_path):
    with pytest.raises(UnknownAgentError):
        CallLog(tmp_path).record("dermatology-intake", {"target": "draft"})


# ---- seed -------------------------------------------------------------------

# The committed seed, never the app's data folder, which changes as the app is used.
SEED = BACKEND / "seed"
TOOLS = scheduling_tools(SlotCalendar.week_from(date(2026, 12, 28)))


def test_seed_fills_an_empty_data_folder(tmp_path):
    seed_if_empty(tmp_path / "data", SEED)
    store = AgentStore(tmp_path / "data")
    assert store.list_agents() == ["arrange", "scheduler"]
    assert store.list_versions("scheduler") == [1]


def test_the_arrange_demo_agent_starts_with_every_card_placed_and_scattered(tmp_path):
    # The layout demo tidies this agent up, so it must start untidy: every node has a
    # position, and no two cards share a row.
    seed_if_empty(tmp_path, SEED)
    store = AgentStore(tmp_path)
    names = {node["name"] for node in store.get_draft("arrange")["nodes"]}
    layout = store.get_layout("arrange")
    assert names <= layout.keys()
    rows = [layout[name]["y"] for name in names]
    assert len(set(rows)) == len(rows)


def test_seed_leaves_a_data_folder_with_agents_alone(tmp_path):
    # An agent deleted by hand, here the seeded scheduler, must not come back.
    store = AgentStore(tmp_path)
    front_desk = store.create_agent("Front Desk", EXAMPLE)
    seed_if_empty(tmp_path, SEED)
    assert store.list_agents() == [front_desk]


def test_every_seeded_agent_is_valid_and_builds(tmp_path):
    seed_if_empty(tmp_path, SEED)
    store = AgentStore(tmp_path)
    for agent_id in store.list_agents():
        versions = [store.get_version(agent_id, n) for n in store.list_versions(agent_id)]
        for graph in [store.get_draft(agent_id), *versions]:
            assert validate(graph, TOOLS.keys()) == []
            AgentBuilder.from_dict(graph, TOOLS)


# ---- scenarios and runs -------------------------------------------------------


BOOKING = {
    "name": "Books a check-up",
    "persona": {"name": "Ana Torres"},
    "goal": "Book a check-up.",
    "expectations": [{"check": "tool", "tool": "book_slot", "status": "booked"}],
}


def test_scenarios_take_their_id_from_the_file_name(tmp_path, scheduler):
    write_json(tmp_path / "agents" / scheduler / "scenarios" / "booking.json", BOOKING)
    assert ScenarioStore(tmp_path).list_scenarios(scheduler) == [{**BOOKING, "id": "booking"}]


def test_no_scenarios_yet(tmp_path, scheduler):
    assert ScenarioStore(tmp_path).list_scenarios(scheduler) == []


def test_delete_a_scenario(tmp_path, scheduler):
    write_json(tmp_path / "agents" / scheduler / "scenarios" / "booking.json", BOOKING)
    scenarios = ScenarioStore(tmp_path)
    scenarios.delete_scenario(scheduler, "booking")
    assert scenarios.list_scenarios(scheduler) == []
    with pytest.raises(UnknownScenarioError):
        scenarios.delete_scenario(scheduler, "booking")


def test_a_scenario_id_cannot_leave_the_folder(tmp_path, scheduler):
    with pytest.raises(UnknownScenarioError):
        ScenarioStore(tmp_path).delete_scenario(scheduler, "../draft")


def test_runs_are_kept_and_saved_under_their_id(tmp_path, scheduler):
    scenarios = ScenarioStore(tmp_path)
    first = scenarios.create_run(scheduler, {"status": "running"})
    second = scenarios.create_run(scheduler, {"status": "running"})
    scenarios.save_run(scheduler, {"id": first, "status": "done"})

    assert scenarios.get_run(scheduler, first) == {"id": first, "status": "done"}
    assert [r["id"] for r in scenarios.list_runs(scheduler)] == [first, second]


def test_an_unknown_run(tmp_path, scheduler):
    with pytest.raises(UnknownRunError):
        ScenarioStore(tmp_path).get_run(scheduler, "2026-12-27T20-00-00-000000-abcd")
    with pytest.raises(UnknownRunError):
        ScenarioStore(tmp_path).get_run(scheduler, "../draft")


def test_a_run_id_is_ascii_letters_digits_and_dashes(tmp_path, scheduler):
    scenarios = ScenarioStore(tmp_path)
    run_id = scenarios.create_run(scheduler, {"status": "done"})
    # A non-ASCII letter, which `str.isalnum` would have let through.
    with pytest.raises(UnknownRunError):
        scenarios.get_run(scheduler, run_id.replace("T", "Ṫ"))


def test_a_restart_stops_the_runs_left_running(tmp_path, scheduler):
    scenarios = ScenarioStore(tmp_path)
    cut_short = scenarios.create_run(scheduler, {"status": "running"})
    finished = scenarios.create_run(scheduler, {"status": "done"})

    scenarios.stop_unfinished_runs()

    stopped = scenarios.get_run(scheduler, cut_short)
    assert (stopped["status"], stopped["error"]) == ("error", "The server restarted before the run finished.")
    assert scenarios.get_run(scheduler, finished) == {"id": finished, "status": "done"}


def test_the_seed_brings_its_scenarios(tmp_path):
    data = tmp_path / "data"
    seed_if_empty(data, BACKEND / "seed")
    ids = [s["id"] for s in ScenarioStore(data).list_scenarios("scheduler")]
    assert ids == ["booking", "cancel", "no-slots", "slot-taken"]
