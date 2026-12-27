#
# Tests for the JSON file storage: agents, drafts, versions, layout and calls.
# Each test gets its own empty folder from pytest's built-in `tmp_path` fixture.
#

import json
from datetime import date
from pathlib import Path

import pytest

from agent_builder import AgentBuilder
from agent_builder.validation import validate
from storage import AgentStore, CallLog, UnknownAgentError, UnknownVersionError, seed_if_empty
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
    assert store.list_agents() == ["scheduler"]
    assert store.list_versions("scheduler") == [1]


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
