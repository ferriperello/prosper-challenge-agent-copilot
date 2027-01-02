#
# Running a set of scenarios as one stored run, for both the Scenarios tab
# (api/scenario_routes.py) and the Copilot (`run_scenarios`).
#
#   create(choice, scenarios)          ->  a stored run, status "running", with progress
#   execute(choice, run, scenarios)    ->  every scenario through ScenarioRunner, progress
#                                          saved after each call, then "done" with the
#                                          results, or "error"
#
# The run is a dict, as stored; the API's `ScenarioRun` model describes its shape.
#

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol

from runtime import AgentChoice
from storage import now

from .models import Scenario, ScenarioResult
from .runner import RUNS_PER_SCENARIO, ScenarioRunner


class RunStore(Protocol):
    """What running scenarios needs from storage; ScenarioStore has it.

    A `Protocol` needs no inheritance: any class with these methods fits.
    """

    def create_run(self, agent_id: str, run: dict) -> str: ...
    def save_run(self, agent_id: str, run: dict) -> None: ...


# Awaited after each call of a run, with the scenario and its progress so far
# (`{"scenario_id", "name", "done", "of"}`).
OnProgress = Callable[[Scenario, dict], Awaitable[None]]


class ScenarioRuns:
    """Runs scenarios against one graph and keeps the stored run up to date."""

    def __init__(self, store: RunStore, runner: ScenarioRunner):
        self._store = store
        self._runner = runner

    def create(self, choice: AgentChoice, scenarios: list[Scenario]) -> dict:
        """Store a new run of `scenarios` on `choice`'s graph, with status "running"."""
        run = {
            "target": choice.target,
            # The graph as it is now, so the result still makes sense after it changes.
            "graph": choice.graph,
            "started_at": now(),
            "status": "running",
            "progress": [{"scenario_id": s.id, "name": s.name, "done": 0, "of": RUNS_PER_SCENARIO} for s in scenarios],
            "results": [],
        }
        run["id"] = self._store.create_run(choice.agent_id, run)
        return run

    async def execute(
        self,
        choice: AgentChoice,
        run: dict,
        scenarios: list[Scenario],
        on_progress: OnProgress | None = None,
    ) -> list[ScenarioResult]:
        """Run every scenario, saving progress after each call.

        The stored run ends "done" with the results, or "error" when the run itself
        breaks; the error is raised again after it's stored, for the caller to report.
        """

        async def one(index: int, scenario: Scenario) -> ScenarioResult:
            async def run_done() -> None:
                progress = run["progress"][index]
                progress["done"] += 1
                self._store.save_run(choice.agent_id, run)
                if on_progress:
                    await on_progress(scenario, progress)

            return await self._runner.run(scenario, choice, run_done)

        try:
            # `gather` runs every scenario at once; the runner limits the calls at once.
            results = await asyncio.gather(*(one(i, s) for i, s in enumerate(scenarios)))
        except Exception as error:
            run.update(status="error", error=str(error) or type(error).__name__, ended_at=now())
            self._store.save_run(choice.agent_id, run)
            raise
        run.update(status="done", results=[r.model_dump(mode="json") for r in results], ended_at=now())
        self._store.save_run(choice.agent_id, run)
        return list(results)
