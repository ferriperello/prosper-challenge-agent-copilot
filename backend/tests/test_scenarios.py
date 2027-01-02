#
# Tests for scenarios (backend/scenarios/): the format, the checks, the judge and
# the caller with the OpenAI client mocked, and the runner with text calls mocked.
#
# Live (`make test-live`): the seeded scenarios against the example agent.
#

import asyncio
import os
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from dotenv import load_dotenv
from pydantic import ValidationError

from runtime import AgentChoice, TextCallError
from scenarios import CalendarSetup, Expectation, Persona, Scenario, ScenarioRunner
from scenarios.caller import LLMCaller
from scenarios.checks import check
from scenarios.judge import _JudgeAnswer, _RuleVerdict, judge
from scenarios.runner import MAX_CALLS_AT_ONCE
from storage.files import read_json
from tools.scheduling import SlotCalendar, scheduling_tools

BACKEND = Path(__file__).parent.parent
EXAMPLE = read_json(BACKEND / "example_flow.json")
SEED_SCENARIOS = BACKEND / "seed" / "agents" / "scheduler" / "scenarios"

# A booking call that never reached `confirm`: the shape the example agent often leaves.
BOOKED_IN_OFFER_TIMES = {
    "agent_id": "scheduler",
    "target": "draft",
    "graph": EXAMPLE,
    "started_at": "2026-12-28T10:00:00+00:00",
    "ended_at": "2026-12-28T10:00:12+00:00",
    "nodes": ["greeting", "collect_details", "offer_times"],
    "tool_calls": [
        {"tool": "check_availability", "args": {}, "result": {"slots": []}},
        {"tool": "book_slot", "args": {"slot": "2026-12-29T09:00", "full_name": "Ana Torres"}, "result": {"status": "booked"}},
    ],
    "ended_by": "caller",
    "transcript": [
        {"role": "assistant", "text": "Hello, I'm the clinic's scheduling assistant."},
        {"role": "user", "text": "I'd like to book a check-up."},
        {"role": "function_call", "function": "check_availability", "args": {}, "result": {"slots": []}},
        {
            "role": "function_call",
            "function": "book_slot",
            "args": {"slot": "2026-12-29T09:00", "full_name": "Ana Torres"},
            "result": {"status": "booked"},
        },
        {"role": "assistant", "text": "You're all set for Tuesday, December 29 at 9 AM."},
    ],
}

ANA = Persona(name="Ana Torres", facts={"date of birth": "June 12th 1990"})


def scenario(*expectations: Expectation, calendar: CalendarSetup = CalendarSetup()) -> Scenario:
    return Scenario(id="booking", name="Books a check-up", persona=ANA, goal="Book a check-up.", calendar=calendar, expectations=list(expectations))


# ---- the format ---------------------------------------------------------------


def test_an_expectation_is_a_check_or_a_rule_not_both():
    with pytest.raises(ValidationError):
        Expectation(check="ends_in", node="confirm", rule="Says goodbye.")
    with pytest.raises(ValidationError):
        Expectation()


def test_a_booking_must_fall_on_a_slot():
    assert CalendarSetup(bookings=[{"weekday": "thursday", "hour": 10, "full_name": "David Kim"}])
    with pytest.raises(ValidationError, match="appointments start at"):
        CalendarSetup(bookings=[{"weekday": "thursday", "hour": 12, "full_name": "David Kim"}])
    with pytest.raises(ValidationError):
        CalendarSetup(bookings=[{"weekday": "saturday", "hour": 10, "full_name": "David Kim"}])


@pytest.mark.parametrize(
    ("expectation", "description"),
    [
        (Expectation(check="ends_in", node="confirm"), "ends in confirm"),
        (Expectation(check="tool", tool="book_slot", status="booked"), "book_slot returns booked"),
        (Expectation(check="tool", tool="book_slot", status="never_called"), "never calls book_slot"),
        (Expectation(check="ended_by", value="agent"), "the call is ended by the agent"),
        (Expectation(rule="Reads the booking back."), "Reads the booking back."),
    ],
)
def test_an_expectation_describes_itself(expectation, description):
    assert expectation.description == description
    # It goes out with the model, and a stored copy with it still loads.
    assert Expectation.model_validate(expectation.model_dump()).description == description


def test_a_check_needs_its_fields():
    with pytest.raises(ValidationError, match="needs node"):
        Expectation(check="ends_in")
    with pytest.raises(ValidationError, match="needs status"):
        Expectation(check="tool", tool="book_slot")


def test_every_seeded_scenario_is_valid_and_names_real_nodes_and_tools():
    nodes = {n["name"] for n in EXAMPLE["nodes"]}
    # Tools come from the catalog, not the agent: a scenario may expect a tool the
    # agent doesn't use yet, as the cancel scenario does.
    tools = scheduling_tools(SlotCalendar.week_from(date(2026, 12, 28))).keys()
    files = sorted(SEED_SCENARIOS.glob("*.json"))
    assert [f.stem for f in files] == ["booking", "cancel", "no-slots", "slot-taken"]
    for file in files:
        seeded = Scenario.model_validate({**read_json(file), "id": file.stem})
        for e in seeded.expectations:
            assert e.node is None or e.node in nodes
            assert e.tool is None or e.tool in tools


# ---- the checks ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("expectation", "passed", "reason"),
    [
        (Expectation(check="ends_in", node="confirm"), False, "The call ended in 'offer_times'."),
        (Expectation(check="ends_in", node="offer_times"), True, "The call ended in 'offer_times'."),
        (Expectation(check="visits", node="collect_details"), True, "greeting → collect_details → offer_times"),
        (Expectation(check="never_visits", node="confirm"), True, "greeting → collect_details → offer_times"),
        (Expectation(check="tool", tool="book_slot", status="booked"), True, "last returned 'booked'"),
        (Expectation(check="tool", tool="book_slot", status="never_called"), False, "called 1 time(s)"),
        (Expectation(check="ended_by", value="agent"), False, "ended by: caller"),
    ],
)
def test_checks_on_a_call_that_booked_but_never_confirmed(expectation, passed, reason):
    verdict = check(expectation, BOOKED_IN_OFFER_TIMES, EXAMPLE)
    assert verdict.passed is passed
    assert reason in verdict.reason
    assert verdict.quote is None


def test_a_check_on_a_node_the_agent_lacks_fails_with_that_reason():
    verdict = check(Expectation(check="ends_in", node="goodbye"), BOOKED_IN_OFFER_TIMES, EXAMPLE)
    assert not verdict.passed
    assert verdict.reason == "The agent has no node 'goodbye'."


def test_a_tool_that_was_never_called():
    record = {**BOOKED_IN_OFFER_TIMES, "tool_calls": []}
    assert not check(Expectation(check="tool", tool="book_slot", status="booked"), record, EXAMPLE).passed
    assert check(Expectation(check="tool", tool="book_slot", status="never_called"), record, EXAMPLE).passed


# ---- the judge ----------------------------------------------------------------


def judge_client(*verdicts: _RuleVerdict) -> MagicMock:
    """An OpenAI client whose structured answer holds these verdicts."""
    client = MagicMock()
    message = SimpleNamespace(parsed=_JudgeAnswer(verdicts=list(verdicts)))
    client.chat.completions.parse = AsyncMock(return_value=SimpleNamespace(choices=[SimpleNamespace(message=message)]))
    return client


def test_the_judge_reads_the_call_and_maps_verdicts_to_rules():
    rules = [Expectation(rule="Reads the booking back."), Expectation(rule="Says goodbye.")]
    client = judge_client(
        _RuleVerdict(rule=2, passed=False, reason="It never says goodbye.", quote=""),
        _RuleVerdict(rule=1, passed=True, reason="It reads the time back.", quote="You're all set for Tuesday, December 29 at 9 AM."),
    )

    verdicts = asyncio.run(judge(rules, BOOKED_IN_OFFER_TIMES, client, "gpt-5.4-mini"))

    assert [(v.expectation.rule, v.passed) for v in verdicts] == [("Reads the booking back.", True), ("Says goodbye.", False)]
    assert verdicts[0].quote == "You're all set for Tuesday, December 29 at 9 AM."
    assert verdicts[1].quote is None
    kwargs = client.chat.completions.parse.await_args.kwargs
    assert kwargs["model"] == "gpt-5.4-mini"
    prompt = kwargs["messages"][1]["content"]
    assert "1. Reads the booking back." in prompt
    assert "Caller: I'd like to book a check-up." in prompt
    assert "(Agent calls book_slot(" in prompt


def test_a_rule_the_judge_skipped_fails():
    verdicts = asyncio.run(judge([Expectation(rule="Says goodbye.")], BOOKED_IN_OFFER_TIMES, judge_client(), "m"))
    assert not verdicts[0].passed
    assert verdicts[0].reason == "The judge gave no verdict."


def test_no_rules_needs_no_judge():
    client = judge_client()
    assert asyncio.run(judge([], BOOKED_IN_OFFER_TIMES, client, "m")) == []
    client.chat.completions.parse.assert_not_awaited()


# ---- the caller ---------------------------------------------------------------


def caller_client(*lines: str) -> MagicMock:
    client = MagicMock()
    responses = [SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=line))]) for line in lines]
    client.chat.completions.create = AsyncMock(side_effect=responses)
    return client


def test_the_caller_says_goodbye_then_hangs_up():
    client = caller_client("I'd like to book a check-up.", "Great, thanks. Bye! [HANG UP]")
    caller = LLMCaller(ANA, "Book a check-up.", client, "gpt-5.4-mini")

    async def talk():
        return [await caller.reply(t) for t in ["Hello, how can I help?", "You're booked.", "Goodbye!"]]

    # The goodbye still reaches the agent; the call ends on the next turn.
    assert asyncio.run(talk()) == ["I'd like to book a check-up.", "Great, thanks. Bye!", None]
    messages = client.chat.completions.create.await_args.kwargs["messages"]
    assert "You are Ana Torres" in messages[0]["content"]
    assert "date of birth: June 12th 1990" in messages[0]["content"]
    # The bot speaks as "user", the caller as "assistant".
    assert messages[1] == {"role": "user", "content": "Hello, how can I help?"}


def test_a_bare_hang_up_ends_the_call_at_once():
    caller = LLMCaller(ANA, "Book a check-up.", caller_client("[HANG UP]"), "m")
    assert asyncio.run(caller.reply("Anything else?")) is None


# ---- the runner ---------------------------------------------------------------


def runner_with(monkeypatch, *outcomes) -> tuple[ScenarioRunner, MagicMock]:
    """A runner whose text calls return (or raise) the given outcomes in turn."""
    calls = AsyncMock(side_effect=list(outcomes))
    monkeypatch.setattr("scenarios.runner.run_text_call", calls)
    make_tools = MagicMock(return_value={})
    return ScenarioRunner(make_tools, judge_client(), "caller-model", "judge-model"), make_tools


CHOICE = AgentChoice("scheduler", "draft", None, EXAMPLE)
CONFIRMED = {**BOOKED_IN_OFFER_TIMES, "nodes": [*BOOKED_IN_OFFER_TIMES["nodes"], "confirm"], "ended_by": "agent"}


def test_a_scenario_passes_only_when_all_three_runs_pass(monkeypatch):
    runner, make_tools = runner_with(monkeypatch, CONFIRMED, CONFIRMED, BOOKED_IN_OFFER_TIMES)
    result = asyncio.run(runner.run(scenario(Expectation(check="ends_in", node="confirm")), CHOICE))
    assert [r.outcome for r in result.runs] == ["passed", "passed", "failed"]
    assert not result.passed


def test_every_run_gets_fresh_tools_set_up_as_the_scenario_says(monkeypatch):
    runner, make_tools = runner_with(monkeypatch, CONFIRMED, CONFIRMED, CONFIRMED)
    full_week = CalendarSetup(free_slots=0)
    asyncio.run(runner.run(scenario(Expectation(check="ends_in", node="confirm"), calendar=full_week), CHOICE))
    assert make_tools.call_count == 3
    assert all(c.args == (full_week,) for c in make_tools.call_args_list)


def test_no_more_calls_run_at_once_than_the_limit(monkeypatch):
    running, most = 0, 0

    async def a_call(*args, **kwargs):
        nonlocal running, most
        running += 1
        most = max(most, running)
        # `sleep(0)` hands control to the other calls, so they all try to run at once.
        await asyncio.sleep(0)
        running -= 1
        return CONFIRMED

    monkeypatch.setattr("scenarios.runner.run_text_call", a_call)
    runner = ScenarioRunner(MagicMock(return_value={}), judge_client(), "caller-model", "judge-model")
    one = scenario(Expectation(check="ends_in", node="confirm"))

    async def five_scenarios():
        return await asyncio.gather(*(runner.run(one, CHOICE) for _ in range(5)))

    results = asyncio.run(five_scenarios())
    assert most == MAX_CALLS_AT_ONCE
    assert all(r.passed for r in results)


def test_a_call_that_could_not_run_is_an_error_not_a_fail(monkeypatch):
    runner, _ = runner_with(monkeypatch, CONFIRMED, TextCallError("rate limited"), CONFIRMED)
    result = asyncio.run(runner.run(scenario(Expectation(check="ends_in", node="confirm")), CHOICE))
    assert [r.outcome for r in result.runs] == ["passed", "error", "passed"]
    assert result.runs[1].error == "rate limited"
    assert not result.passed


def test_hitting_the_turn_limit_fails_the_run(monkeypatch):
    stuck = {**BOOKED_IN_OFFER_TIMES, "ended_by": "turn_limit"}
    runner, _ = runner_with(monkeypatch, stuck, stuck, stuck)
    result = asyncio.run(runner.run(scenario(Expectation(check="visits", node="offer_times")), CHOICE))
    run = result.runs[0]
    assert run.outcome == "failed"
    assert [v.passed for v in run.verdicts] == [True, False]
    assert "limit of 15 caller turns" in run.verdicts[1].reason


def test_verdicts_keep_the_scenario_order_and_progress_is_reported(monkeypatch):
    runner, _ = runner_with(monkeypatch, CONFIRMED, CONFIRMED, CONFIRMED)
    runner._client = judge_client(_RuleVerdict(rule=1, passed=True, reason="It does.", quote="You're all set."))
    done = []

    async def on_run_done():
        done.append(1)

    expectations = [Expectation(check="tool", tool="book_slot", status="booked"), Expectation(rule="Reads the booking back."), Expectation(check="ends_in", node="confirm")]
    result = asyncio.run(runner.run(scenario(*expectations), CHOICE, on_run_done))
    assert [v.expectation for v in result.runs[0].verdicts] == expectations
    assert len(done) == 3
    assert result.passed


# ---- live: the seeded scenarios on the example agent --------------------------


@pytest.fixture
def live_runner():
    """A runner on the real OpenAI API, with fresh calendars as the server builds them."""
    load_dotenv(BACKEND / ".env")
    if not os.environ.get("OPENAI_API_KEY"):
        pytest.skip("needs OPENAI_API_KEY in backend/.env")
    from datetime import date

    from openai import AsyncOpenAI

    from tools.scheduling import SlotCalendar, scheduling_tools

    def fresh_tools(setup: CalendarSetup):
        bookings = [(b.weekday, b.hour, b.full_name) for b in setup.bookings]
        return scheduling_tools(
            SlotCalendar.week_from(date(2026, 12, 28), setup.free_slots, setup.taken_during_call, bookings)
        )

    return ScenarioRunner(fresh_tools, AsyncOpenAI(), "gpt-5.4", "gpt-5.4-mini")


def seeded(name: str) -> Scenario:
    return Scenario.model_validate({**read_json(SEED_SCENARIOS / f"{name}.json"), "id": name})


@pytest.mark.live
def test_live_the_booking_scenario_passes(live_runner):
    result = asyncio.run(live_runner.run(seeded("booking"), CHOICE))
    assert [r.outcome for r in result.runs] == ["passed"] * 3, [r.verdicts for r in result.runs]


@pytest.mark.live
def test_live_expecting_confirm_on_the_example_agent_runs_without_errors(live_runner):
    # The example agent often stops in offer_times; whether it fails 1, 2 or 3 runs
    # varies, so only that the runs ran and were judged is certain.
    confirm = seeded("booking").model_copy(update={"expectations": [Expectation(check="ends_in", node="confirm")]})
    result = asyncio.run(live_runner.run(confirm, CHOICE))
    assert all(r.outcome in ("passed", "failed") for r in result.runs), [r.error for r in result.runs]
