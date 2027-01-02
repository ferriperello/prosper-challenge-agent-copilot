#
# The scenario routes: list and delete an agent's scenarios, and run them against
# its draft. A run takes 10-30 seconds, so it runs as a background task: starting
# one answers at once, and the editor reads it back until it's done.
#

import asyncio
from collections.abc import Iterable
from dataclasses import asdict

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from loguru import logger

from agent_builder import has_errors, validate
from runtime import AgentChoice
from scenarios import Scenario, ScenarioRuns
from storage import AgentStore, ScenarioStore, UnknownScenarioError

from .models import IssueModel, IssuesResponse
from .not_found import not_found
from .scenario_models import LastResult, RunRequest, ScenarioItem, ScenarioRun


def create_scenario_router(
    store: AgentStore,
    scenarios: ScenarioStore,
    runs: ScenarioRuns,
    tool_names: Iterable[str],
) -> APIRouter:
    """Routes for an agent's scenarios and their runs."""
    router = APIRouter(generate_unique_id_function=lambda route: route.name)
    tool_names = list(tool_names)
    # Background runs are kept here while they run: asyncio holds only a weak
    # reference to a task, so one nobody refers to could be garbage collected.
    running: set[asyncio.Task] = set()

    @router.get("/agents/{agent_id}/scenarios", response_model=list[ScenarioItem])
    async def list_scenarios(agent_id: str):
        """Each scenario, with the result of the latest run that tested it."""
        with not_found():
            latest = _latest_results(scenarios.list_runs(agent_id))
            return [
                ScenarioItem(scenario=Scenario.model_validate(s), last_result=latest.get(s["id"]))
                for s in scenarios.list_scenarios(agent_id)
            ]

    @router.delete("/agents/{agent_id}/scenarios/{scenario_id}", status_code=204)
    async def delete_scenario(agent_id: str, scenario_id: str):
        with not_found():
            scenarios.delete_scenario(agent_id, scenario_id)

    @router.post(
        "/agents/{agent_id}/runs",
        response_model=ScenarioRun,
        status_code=202,
        responses={422: {"model": IssuesResponse}},
    )
    async def start_run(agent_id: str, request: RunRequest):
        """Start running scenarios against the draft: all of them, or the ones named.

        Refused with the issues when the draft has errors, since no call could run.
        """
        with not_found():
            graph = store.get_draft(agent_id)
            issues = [IssueModel(**asdict(i)) for i in validate(graph, tool_names)]
            if has_errors(issues):
                body = IssuesResponse(issues=issues).model_dump(exclude_unset=True)
                return JSONResponse(status_code=422, content=body)
            chosen = _chosen(scenarios.list_scenarios(agent_id), request.scenario_ids)
            choice = AgentChoice(agent_id, "draft", None, graph)
            run = runs.create(choice, chosen)
        task = asyncio.create_task(_run(choice, run, chosen))
        running.add(task)
        task.add_done_callback(running.discard)
        return ScenarioRun.model_validate(run)

    @router.get("/agents/{agent_id}/runs/{run_id}", response_model=ScenarioRun)
    async def get_run(agent_id: str, run_id: str):
        with not_found():
            return ScenarioRun.model_validate(scenarios.get_run(agent_id, run_id))

    async def _run(choice: AgentChoice, run: dict, chosen: list[Scenario]) -> None:
        """Runs every chosen scenario in the background."""
        try:
            await runs.execute(choice, run, chosen)
        # A failure here is ours, not the agent's: `execute` stored it on the run, so
        # the run shows it instead of hanging. The log keeps the traceback for us.
        except Exception:
            # `logger.exception` logs at error level with the traceback of the error being handled.
            logger.exception(f"Scenario run {run['id']} failed")

    return router


def _chosen(stored: list[dict], ids: list[str] | None) -> list[Scenario]:
    """The scenarios a run tests: all, or the ones named, in the order named."""
    by_id = {s["id"]: s for s in stored}
    if ids is None:
        return [Scenario.model_validate(s) for s in stored]
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise UnknownScenarioError(", ".join(unknown))
    return [Scenario.model_validate(by_id[i]) for i in ids]


def _latest_results(runs: list[dict]) -> dict[str, LastResult]:
    """For each scenario id, how it did in the latest finished run on the draft that tested it."""
    latest: dict[str, LastResult] = {}
    # Runs are oldest first, so a later run overwrites an earlier one. Runs on the
    # Copilot's proposal tested a graph that isn't the draft, so they don't count.
    for run in runs:
        if run.get("target") == "proposal":
            continue
        for result in run.get("results", []):
            outcomes = [r["outcome"] for r in result["runs"]]
            latest[result["scenario"]["id"]] = LastResult(
                run_id=run["id"], passed=result["passed"], outcomes=outcomes
            )
    return latest

