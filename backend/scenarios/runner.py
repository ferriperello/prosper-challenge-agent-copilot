#
# Running a scenario: 3 text calls in parallel against one graph, each with its
# own simulated caller and its own fresh calendar, then the checks and the judge
# on each call.
#
#   scenario  ->  3 x run_text_call(graph, fresh tools, LLMCaller)
#             ->  checks (code) + judge (LLM)  ->  ScenarioResult
#

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Optional

from openai import AsyncOpenAI

from agent_builder.tool import Tool
from runtime import AgentChoice, run_text_call

from .caller import LLMCaller
from .checks import check
from .judge import judge
from .models import CalendarSetup, Expectation, RunResult, Scenario, ScenarioResult, Verdict

RUNS_PER_SCENARIO = 3

# The most caller turns a scenario call takes. A booking takes 5 or 6.
MAX_TURNS = 15

# The most scenario calls that run at once, across every run: 3 scenarios' worth. More
# would risk OpenAI's rate limits on a smaller key, and each call shares the event
# loop with live voice calls.
MAX_CALLS_AT_ONCE = 9

# Builds a fresh tool catalog for one run, on a calendar set up as the scenario says.
ToolFactory = Callable[[CalendarSetup], Mapping[str, Tool]]


class ScenarioRunner:
    """Runs scenarios with the caller and judge models, on fresh tools per run."""

    def __init__(self, make_tools: ToolFactory, client: AsyncOpenAI, caller_model: str, judge_model: str):
        self._make_tools = make_tools
        self._client = client
        self._caller_model = caller_model
        self._judge_model = judge_model
        # A semaphore lets at most N tasks inside `async with` at once; the rest wait.
        self._slots = asyncio.Semaphore(MAX_CALLS_AT_ONCE)

    async def run(
        self,
        scenario: Scenario,
        choice: AgentChoice,
        on_run_done: Optional[Callable[[], Awaitable[None]]] = None,
    ) -> ScenarioResult:
        """Runs the scenario `RUNS_PER_SCENARIO` times at once against the chosen graph,
        within the runner's limit of calls at once.

        `on_run_done` is awaited as each run finishes, for progress.
        """

        async def one_run() -> RunResult:
            async with self._slots:
                result = await self._run_once(scenario, choice)
            if on_run_done:
                await on_run_done()
            return result

        # `gather` runs the coroutines at the same time and returns their results in order.
        runs = await asyncio.gather(*(one_run() for _ in range(RUNS_PER_SCENARIO)))
        return ScenarioResult(scenario=scenario, runs=list(runs))

    async def _run_once(self, scenario: Scenario, choice: AgentChoice) -> RunResult:
        caller = LLMCaller(scenario.persona, scenario.goal, self._client, self._caller_model)
        try:
            record = await run_text_call(choice, self._make_tools(scenario.calendar), caller, max_turns=MAX_TURNS)
        # Any failure to run (API errors, a silent bot) says nothing about the agent.
        except Exception as error:
            return RunResult(outcome="error", error=str(error) or type(error).__name__)

        rules = [e for e in scenario.expectations if e.rule is not None]
        try:
            # `iter` gives the judge's verdicts one at a time, in the rules' order.
            judged = iter(await judge(rules, record, self._client, self._judge_model))
        except Exception as error:
            return RunResult(outcome="error", record=record, error=f"The judge failed: {error}")

        # One verdict per expectation, in the scenario's order.
        verdicts = [
            check(e, record, choice.graph) if e.check is not None else next(judged) for e in scenario.expectations
        ]
        if record.get("ended_by") == "turn_limit":
            verdicts.append(_turn_limit(scenario))
        passed = all(v.passed for v in verdicts)
        return RunResult(outcome="passed" if passed else "failed", verdicts=verdicts, record=record)


def _turn_limit(scenario: Scenario) -> Verdict:
    """Hitting the turn limit fails a run, whatever the expectations say."""
    return Verdict(
        expectation=Expectation(check="ended_by", value="agent"),
        passed=False,
        reason=f"The call never ended by itself: it hit the limit of {MAX_TURNS} caller turns.",
    )
