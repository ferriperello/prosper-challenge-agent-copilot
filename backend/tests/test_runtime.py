#
# Tests for what a call needs around the agent: which graph runs, the call
# record, and the builder's node callback.
#

# `asyncio.run` runs one async function to the end from ordinary code.
import asyncio
from datetime import date
# `AsyncMock` is a stand-in object whose calls can be awaited and checked afterwards.
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent_builder import AgentBuilder
from runtime import CallRecorder, choose_agent
from runtime.recorder import transcript
from storage import AgentStore, UnknownAgentError, UnknownVersionError
from tools.scheduling import SlotCalendar, scheduling_tools

# A Monday, so the calendar's week is December 28 to January 1.
MONDAY = date(2026, 12, 28)


@pytest.fixture
def store(data) -> AgentStore:
    # `data` is the scheduler agent in a temporary folder, from conftest.py.
    return AgentStore(data)


@pytest.fixture
def tools():
    return scheduling_tools(SlotCalendar.week_from(MONDAY))


# ---- choosing the agent -----------------------------------------------------


def test_no_body_runs_the_scheduler_latest_version(store):
    choice = choose_agent(store, None)
    assert (choice.agent_id, choice.target, choice.version) == ("scheduler", "latest", 1)
    assert choice.graph == store.get_version("scheduler", 1)


def test_latest_picks_the_highest_version(store):
    store.save_version("scheduler")
    choice = choose_agent(store, {"agent_id": "scheduler", "target": "latest"})
    assert choice.version == 2


def test_draft_runs_the_draft_without_a_version(store):
    draft = store.get_draft("scheduler")
    draft["persona"] = "You are Maya, the front desk of Prosper Clinic."
    store.save_draft("scheduler", draft)
    choice = choose_agent(store, {"agent_id": "scheduler", "target": "draft"})
    assert (choice.target, choice.version) == ("draft", None)
    assert choice.graph["persona"] == "You are Maya, the front desk of Prosper Clinic."


def test_unknown_agent(store):
    with pytest.raises(UnknownAgentError):
        choose_agent(store, {"agent_id": "dermatology-intake", "target": "draft"})


def test_latest_of_an_agent_with_no_version(store):
    agent_id = store.create_agent("Dermatology Intake", store.get_draft("scheduler"))
    with pytest.raises(UnknownVersionError):
        choose_agent(store, {"agent_id": agent_id, "target": "latest"})


# ---- the call record ---------------------------------------------------------


MESSAGES = [
    {"role": "system", "content": "You are a friendly receptionist for Prosper Clinic."},
    {"role": "developer", "content": "Greet the caller and ask why they are calling."},
    {"role": "assistant", "content": "Hi, this is Prosper Clinic. How can I help you today?"},
    {"role": "user", "content": "I'd like to book a check-up."},
    # A turn where the LLM only calls a function has no text.
    {"role": "assistant", "content": None, "tool_calls": [{"id": "call_1", "type": "function"}]},
    {"role": "tool", "tool_call_id": "call_1", "content": '{"status": "success"}'},
    {"role": "assistant", "content": [{"type": "text", "text": "Sure. What's your full name?"}]},
]


def test_transcript_keeps_only_text_turns():
    assert transcript(MESSAGES) == [
        {"role": "assistant", "text": "Hi, this is Prosper Clinic. How can I help you today?"},
        {"role": "user", "text": "I'd like to book a check-up."},
        {"role": "assistant", "text": "Sure. What's your full name?"},
    ]


def test_record_of_a_version_holds_its_number_not_the_graph(store, tools):
    recorder = CallRecorder(choose_agent(store, None))
    for node in ["greeting", "collect_details", "offer_times"]:
        recorder.node_entered(node)
    wrapped = recorder.wrap_tools(tools)
    wrapped["book_slot"].run({"slot": "2026-12-29T10:00", "full_name": "Ana Torres"})

    record = recorder.finish(MESSAGES, "agent")

    assert record["agent_id"] == "scheduler"
    assert (record["target"], record["version"]) == ("latest", 1)
    assert "graph" not in record
    assert record["nodes"] == ["greeting", "collect_details", "offer_times"]
    [call] = record["tool_calls"]
    assert call["tool"] == "book_slot"
    assert call["args"] == {"slot": "2026-12-29T10:00", "full_name": "Ana Torres"}
    assert call["result"]["status"] == "booked"
    assert len(record["transcript"]) == 3
    assert record["started_at"] <= record["ended_at"]
    assert record["ended_by"] == "agent"


def test_last_node_follows_the_call(store):
    recorder = CallRecorder(choose_agent(store, None))
    assert recorder.last_node is None
    recorder.node_entered("greeting")
    recorder.node_entered("collect_details")
    assert recorder.last_node == "collect_details"


def test_record_of_the_draft_keeps_a_copy_of_the_graph(store):
    choice = choose_agent(store, {"agent_id": "scheduler", "target": "draft"})
    record = CallRecorder(choice).finish([], "caller")
    assert record["graph"] == store.get_draft("scheduler")
    assert "version" not in record


def test_wrapped_tools_share_the_calendar(tools, store):
    # A slot booked through the wrapped tools is gone for the next call too.
    wrapped = CallRecorder(choose_agent(store, None)).wrap_tools(tools)
    wrapped["book_slot"].run({"slot": "2026-12-29T10:00", "full_name": "Ana Torres"})
    free = [s["id"] for s in tools["check_availability"].run({"weekday": "tuesday"})["slots"]]
    assert "2026-12-29T10:00" not in free


# ---- the builder's node callback ---------------------------------------------


def test_edge_calls_on_node_with_its_target(store, tools):
    on_node = AsyncMock()
    builder = AgentBuilder.from_dict(store.get_version("scheduler", 1), tools, on_node)
    edge = builder.build_initial_node()["functions"][0]

    # The handler only needs the flow manager's `state` dict.
    flow_manager = MagicMock(state={})
    asyncio.run(edge.handler({"intent": "book"}, flow_manager))

    on_node.assert_awaited_once_with("collect_details")
