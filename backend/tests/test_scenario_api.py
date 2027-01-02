#
# Tests for the scenario routes: listing and deleting scenarios, and runs that go
# on in the background. The scenario runner is mocked, so no call is made; the
# routes, the storage and the background task are real.
#

import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import create_scenario_router
from scenarios import RunResult, Scenario, ScenarioResult, ScenarioRuns
from storage import AgentStore, ScenarioStore
from storage.files import read_json, write_json

TOOL_NAMES = ["check_availability", "book_slot"]

BOOKING = {
    "name": "Books a check-up",
    "persona": {"name": "Ana Torres"},
    "goal": "Book a check-up.",
    "expectations": [{"check": "tool", "tool": "book_slot", "status": "booked"}],
}
CANCEL = {
    "name": "A caller who wants to cancel",
    "persona": {"name": "David Kim"},
    "goal": "Cancel his appointment on Thursday at 10 AM.",
    "expectations": [{"check": "tool", "tool": "book_slot", "status": "never_called"}],
}


def result(scenario: Scenario, *outcomes: str) -> ScenarioResult:
    return ScenarioResult(scenario=scenario, runs=[RunResult(outcome=o) for o in outcomes])


@pytest.fixture
def runner() -> MagicMock:
    runner = MagicMock()

    # Booking passes 3/3; cancel fails one run.
    async def run(scenario, choice, on_run_done=None):
        if on_run_done:
            await on_run_done()
        outcomes = ("passed",) * 3 if scenario.id == "booking" else ("passed", "failed", "passed")
        return result(scenario, *outcomes)

    runner.run = AsyncMock(side_effect=run)
    return runner


@pytest.fixture
def client(data, runner) -> TestClient:
    write_json(data / "agents" / "scheduler" / "scenarios" / "booking.json", BOOKING)
    write_json(data / "agents" / "scheduler" / "scenarios" / "cancel.json", CANCEL)
    app = FastAPI()
    app.include_router(create_scenario_router(AgentStore(data), ScenarioStore(data), ScenarioRuns(ScenarioStore(data), runner), TOOL_NAMES))
    return TestClient(app)


def finished(client: TestClient, run_id: str) -> dict:
    """Reads the run until its background task is done."""
    for _ in range(100):
        run = client.get(f"/agents/scheduler/runs/{run_id}").json()
        if run["status"] != "running":
            return run
        time.sleep(0.01)
    raise AssertionError("the run never finished")


def test_list_scenarios_before_any_run(client):
    items = client.get("/agents/scheduler/scenarios").json()
    assert [i["scenario"]["id"] for i in items] == ["booking", "cancel"]
    assert all(i["last_result"] is None for i in items)


def test_a_run_tests_every_scenario_against_the_draft(client, runner, data):
    started = client.post("/agents/scheduler/runs", json={})
    assert started.status_code == 202
    run = started.json()
    assert run["status"] == "running"
    assert run["target"] == "draft"
    assert run["graph"] == read_json(data / "agents" / "scheduler" / "draft.json")
    assert [(p["scenario_id"], p["of"]) for p in run["progress"]] == [("booking", 3), ("cancel", 3)]

    done = finished(client, run["id"])
    assert done["status"] == "done"
    assert [(r["scenario"]["id"], r["passed"]) for r in done["results"]] == [("booking", True), ("cancel", False)]
    assert [p["done"] for p in done["progress"]] == [1, 1]
    choice = runner.run.await_args.args[1]
    assert (choice.agent_id, choice.target) == ("scheduler", "draft")


def test_the_list_shows_each_scenarios_latest_result(client):
    run = client.post("/agents/scheduler/runs", json={}).json()
    finished(client, run["id"])
    items = {i["scenario"]["id"]: i["last_result"] for i in client.get("/agents/scheduler/scenarios").json()}
    assert items["booking"] == {"run_id": run["id"], "passed": True, "outcomes": ["passed"] * 3}
    assert items["cancel"]["outcomes"] == ["passed", "failed", "passed"]



def test_the_list_ignores_runs_on_the_copilots_proposal(client, data):
    run = client.post("/agents/scheduler/runs", json={}).json()
    finished(client, run["id"])
    # A later run on a proposal's graph, as the Copilot stores it: booking failed there.
    proposal_run = {**client.get(f"/agents/scheduler/runs/{run['id']}").json(), "target": "proposal"}
    proposal_run["results"][0]["runs"] = [{"outcome": "failed"}] * 3
    proposal_run["id"] = ScenarioStore(data).create_run("scheduler", proposal_run)

    items = {i["scenario"]["id"]: i["last_result"] for i in client.get("/agents/scheduler/scenarios").json()}
    assert items["booking"]["run_id"] == run["id"] and items["booking"]["passed"]
    # It's still readable by id, for the Copilot's chat.
    assert client.get(f"/agents/scheduler/runs/{proposal_run['id']}").json()["target"] == "proposal"

def test_a_run_of_named_scenarios_only(client, runner):
    run = client.post("/agents/scheduler/runs", json={"scenario_ids": ["cancel"]}).json()
    finished(client, run["id"])
    assert [p["scenario_id"] for p in run["progress"]] == ["cancel"]
    assert runner.run.await_count == 1


def test_a_run_of_an_unknown_scenario(client):
    assert client.post("/agents/scheduler/runs", json={"scenario_ids": ["reschedule"]}).status_code == 404


def test_a_draft_with_errors_is_not_run(client, data, runner):
    draft = read_json(data / "agents" / "scheduler" / "draft.json")
    draft["initial_node"] = "welcome"
    write_json(data / "agents" / "scheduler" / "draft.json", draft)

    refused = client.post("/agents/scheduler/runs", json={})

    assert refused.status_code == 422
    assert any(i["severity"] == "error" for i in refused.json()["issues"])
    runner.run.assert_not_awaited()


def test_a_failure_in_the_run_shows_on_the_run(client, runner):
    runner.run.side_effect = RuntimeError("disk full")
    run = client.post("/agents/scheduler/runs", json={}).json()
    done = finished(client, run["id"])
    assert done["status"] == "error"
    assert done["error"] == "disk full"
    assert done["ended_at"]


def test_delete_a_scenario(client):
    assert client.delete("/agents/scheduler/scenarios/cancel").status_code == 204
    assert [i["scenario"]["id"] for i in client.get("/agents/scheduler/scenarios").json()] == ["booking"]
    assert client.delete("/agents/scheduler/scenarios/cancel").status_code == 404


def test_unknown_agent_and_run(client):
    assert client.get("/agents/dermatology-intake/scenarios").status_code == 404
    assert client.get("/agents/scheduler/runs/2026-12-27T20-00-00-000000-abcd").status_code == 404
