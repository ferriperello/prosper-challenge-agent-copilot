#
# Request and response bodies of the scenario routes. A run's results reuse the
# scenario models from `scenarios/`.
#

from typing import Literal, Optional

from pydantic import BaseModel

from scenarios import Scenario, ScenarioResult


class LastResult(BaseModel):
    """How a scenario did in the latest run that tested it."""

    run_id: str
    passed: bool
    # One outcome per call: "passed", "failed" or "error".
    outcomes: list[str]


class ScenarioItem(BaseModel):
    scenario: Scenario
    last_result: Optional[LastResult] = None


class RunRequest(BaseModel):
    """Which scenarios to run; all of them when `scenario_ids` is left out."""

    scenario_ids: Optional[list[str]] = None


class ScenarioProgress(BaseModel):
    scenario_id: str
    name: str
    # Calls finished out of the calls this scenario makes.
    done: int
    of: int


class ScenarioRun(BaseModel):
    """One run of some scenarios against a copy of the draft, or of the Copilot's proposal."""

    id: str
    # "proposal" for the Copilot's runs on its proposal; the Copilot's runs on the draft
    # are "draft" like the Scenarios tab's.
    target: Literal["draft", "proposal"]
    # The graph as it was when the run started; it may have changed since.
    graph: dict
    started_at: str
    ended_at: Optional[str] = None
    status: Literal["running", "done", "error"]
    progress: list[ScenarioProgress]
    results: list[ScenarioResult] = []
    error: Optional[str] = None
