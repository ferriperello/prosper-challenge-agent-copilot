#
# Tests for text calls (runtime/text_call.py).
#
# Offline: the turn tracker, fed the frame sequences a real call produces, through
# Pipecat's own test pipeline; the scripted caller; and the rules that end a call.
#
# Live (`make test-live`): two real calls on OpenAI. They cost about a cent each
# and take about ten seconds, so `make test` leaves them out.
#

import asyncio
import os
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from dotenv import load_dotenv
from pipecat.frames.frames import (
    FunctionCallFromLLM,
    FunctionCallResultFrame,
    FunctionCallsStartedFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMMessagesAppendFrame,
    LLMTextFrame,
)
from pipecat.tests.utils import run_test

from runtime import AgentChoice, ScriptedCaller, run_text_call
from runtime import TextCallError
from runtime.text_call import TurnTracker, _converse
from storage.files import read_json
from tools.scheduling import SlotCalendar, scheduling_tools


EXAMPLE_FLOW = Path(__file__).parent.parent / "example_flow.json"

# A Monday, so the calendar's week is December 28 to January 1.
MONDAY = date(2026, 12, 28)


def call(name: str, call_id: str) -> FunctionCallFromLLM:
    return FunctionCallFromLLM(function_name=name, tool_call_id=call_id, arguments={}, context=None)


def result(name: str, call_id: str) -> FunctionCallResultFrame:
    return FunctionCallResultFrame(function_name=name, tool_call_id=call_id, arguments={}, result={})


def text(words: str) -> LLMTextFrame:
    return LLMTextFrame(text=words)


def track(frames) -> TurnTracker:
    """Sends the frames through a tracker in Pipecat's test pipeline, and returns it."""
    tracker = TurnTracker()
    asyncio.run(run_test(tracker, frames_to_send=frames))
    return tracker


# ---- when a bot turn is complete --------------------------------------------


def test_a_plain_answer_is_a_complete_turn():
    tracker = track(
        [LLMFullResponseStartFrame(), text("Hi, this is Prosper Clinic. "), text("How can I help?"), LLMFullResponseEndFrame()]
    )
    assert tracker.turn_done.is_set()
    assert tracker.last_turn == "Hi, this is Prosper Clinic. How can I help?"


def test_a_response_that_calls_a_function_is_not_a_complete_turn():
    # The LLM asked for a tool and stopped; it runs again once the result is back.
    tracker = track(
        [LLMFullResponseStartFrame(), FunctionCallsStartedFrame([call("check_availability", "c1")]), LLMFullResponseEndFrame()]
    )
    assert not tracker.turn_done.is_set()


def test_the_turn_completes_after_the_function_result_and_the_answer():
    tracker = track(
        [
            LLMFullResponseStartFrame(),
            text("Let me check. "),
            FunctionCallsStartedFrame([call("check_availability", "c1")]),
            LLMFullResponseEndFrame(),
            result("check_availability", "c1"),
            LLMFullResponseStartFrame(),
            text("Tuesday at 9 AM or 10 AM?"),
            LLMFullResponseEndFrame(),
        ]
    )
    assert tracker.turn_done.is_set()
    # The turn's text spans both responses.
    assert tracker.last_turn == "Let me check. Tuesday at 9 AM or 10 AM?"


def test_a_turn_waits_for_every_parallel_function_call():
    # Two calls in one response; only one result is back when another response ends.
    tracker = track(
        [
            LLMFullResponseStartFrame(),
            FunctionCallsStartedFrame([call("check_availability", "c1"), call("record_details", "c2")]),
            LLMFullResponseEndFrame(),
            result("check_availability", "c1"),
            LLMFullResponseStartFrame(),
            LLMFullResponseEndFrame(),
        ]
    )
    assert not tracker.turn_done.is_set()


# ---- the scripted caller -----------------------------------------------------


def test_the_scripted_caller_says_its_lines_then_hangs_up():
    caller = ScriptedCaller(["I'd like to book a check-up.", "Tuesday works."])

    async def replies():
        return [await caller.reply("bot turn") for _ in range(3)]

    assert asyncio.run(replies()) == ["I'd like to book a check-up.", "Tuesday works.", None]


# ---- how a call ends ---------------------------------------------------------


def converse(caller, *, end_node_after: int = 0, max_turns: int = 20):
    """Runs the conversation loop with the bot's turns always complete.

    `end_node_after` puts the call in an end node after that many caller turns
    (0: never). Returns how the call ended and the frames sent to the agent.
    """
    tracker = TurnTracker()
    tracker.turn_done.set()
    worker = AsyncMock()
    core = MagicMock()

    async def queue_frame(frame):
        # Each caller turn gets an answer at once.
        tracker.turn_done.set()
        if end_node_after and worker.queue_frame.await_count >= end_node_after:
            core.in_end_node.return_value = True

    worker.queue_frame.side_effect = queue_frame
    core.in_end_node.return_value = False

    async def run():
        # A call that never ends by itself, as when the agent never reaches an end node.
        running = asyncio.get_running_loop().create_future()
        ended_by = await _converse(core, tracker, worker, running, asyncio.Event(), caller, max_turns)
        running.cancel()
        return ended_by

    ended_by = asyncio.run(run())
    sent = [c.args[0] for c in worker.queue_frame.await_args_list]
    return ended_by, sent


def test_the_caller_hanging_up_ends_the_call():
    ended_by, sent = converse(ScriptedCaller(["I'd like to book a check-up."]))
    assert ended_by == "caller"
    assert len(sent) == 1
    assert isinstance(sent[0], LLMMessagesAppendFrame)
    assert sent[0].messages == [{"role": "user", "content": "I'd like to book a check-up."}]
    assert sent[0].run_llm


def test_a_call_that_never_ends_stops_at_the_turn_limit():
    ended_by, sent = converse(ScriptedCaller(["Hello?"] * 10), max_turns=3)
    assert ended_by == "turn_limit"
    assert len(sent) == 3


def test_a_turn_in_an_end_node_is_never_answered(monkeypatch):
    # The fake call never closes, so don't wait the real grace period for it.
    # `monkeypatch.setattr` changes a module's value for this test only.
    monkeypatch.setattr("runtime.text_call.END_GRACE_SECS", 0.01)
    # After the second caller turn the call is in an end node; the third line is never sent.
    lines = ["I'd like to book a check-up.", "Tuesday at 9 works.", "Thanks, bye!"]
    ended_by, sent = converse(ScriptedCaller(lines), end_node_after=2)
    assert ended_by == "agent"
    assert [frame.messages[0]["content"] for frame in sent] == lines[:2]


def stalled(failed: asyncio.Event):
    """Runs the conversation loop with a bot whose turn never completes."""
    worker = AsyncMock()
    core = MagicMock()
    core.in_end_node.return_value = False

    async def run():
        running = asyncio.get_running_loop().create_future()
        try:
            return await _converse(core, TurnTracker(), worker, running, failed, ScriptedCaller(["Hello?"]), 20)
        finally:
            running.cancel()

    return asyncio.run(run()), worker


def test_a_pipeline_error_stops_the_conversation_at_once():
    # The error is reported by run_text_call, from what the pipeline said.
    failed = asyncio.Event()
    failed.set()
    _, worker = stalled(failed)
    worker.queue_frame.assert_not_awaited()


def test_a_bot_that_never_answers_is_an_error(monkeypatch):
    monkeypatch.setattr("runtime.text_call.TURN_TIMEOUT_SECS", 0.01)
    with pytest.raises(TextCallError, match="didn't answer"):
        stalled(asyncio.Event())


# ---- live calls on OpenAI ----------------------------------------------------

BOOKING = [
    "Hi, I'd like to book an appointment please.",
    "My name is Ana Torres, born June 12th 1990. It's for a routine check-up.",
    "Tuesday works for me, any time.",
    "The first one is fine.",
    "Yes, that's right. Thanks!",
]

# The one sentence that fixes the agent never reaching `confirm` after booking.
FIX = " After book_slot confirms the booking, call select_time with the booked slot to move on."


@pytest.fixture
def openai_key():
    """Loads `backend/.env`, as bot.py does, and skips the test without an OpenAI key."""
    load_dotenv(Path(__file__).parent.parent / ".env")
    if not os.environ.get("OPENAI_API_KEY"):
        pytest.skip("needs OPENAI_API_KEY in backend/.env")


def live_call(graph: dict) -> dict:
    choice = AgentChoice("scheduler", "draft", None, graph)
    tools = scheduling_tools(SlotCalendar.week_from(MONDAY))
    return asyncio.run(run_text_call(choice, tools, ScriptedCaller(BOOKING), max_turns=len(BOOKING)))


@pytest.mark.live
def test_live_the_example_agent_books_and_the_record_says_how_it_ended(openai_key):
    # The example agent often never moves on to `confirm` after booking, but not
    # always: what it does varies from run to run. The record must match either way.
    record = live_call(read_json(EXAMPLE_FLOW))
    booked = [c for c in record["tool_calls"] if c["tool"] == "book_slot"]
    assert booked and booked[-1]["result"]["status"] == "booked"
    if record["nodes"][-1] == "confirm":
        assert record["ended_by"] == "agent"
    else:
        # It didn't end by itself: the caller ran out of lines, or the turns did.
        assert record["ended_by"] in ("caller", "turn_limit")


@pytest.mark.live
def test_live_the_fixed_agent_confirms_and_ends_the_call(openai_key):
    graph = read_json(EXAMPLE_FLOW)
    offer_times = next(node for node in graph["nodes"] if node["name"] == "offer_times")
    offer_times["task_messages"][-1]["content"] += FIX
    record = live_call(graph)
    assert record["nodes"][-1] == "confirm"
    assert record["ended_by"] == "agent"
    assert record["transcript"][-1]["role"] == "assistant"
