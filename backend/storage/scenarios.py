#
# ScenarioStore: each agent's scenarios, and the runs that tested them.
#
#   <root>/agents/<id>/scenarios/<scenario id>.json   one scenario each
#   <root>/agents/<id>/runs/<run id>.json             every run, kept
#
# Files hold plain dicts; the scenario models in `scenarios/` give them shape.
#

import secrets
from datetime import datetime, timezone
from pathlib import Path

from .agents import AGENT_ID, agent_folder, slug
from .files import RECORD_ID, read_json, write_json


class UnknownScenarioError(LookupError):
    """Raised when an agent has no scenario with that id."""


class UnknownRunError(LookupError):
    """Raised when an agent has no run with that id."""


class ScenarioStore:
    """Scenarios and their runs, as JSON files under each agent."""

    def __init__(self, root: Path):
        self._agents = root / "agents"

    def list_scenarios(self, agent_id: str) -> list[dict]:
        """Every scenario of one agent, sorted by id."""
        folder = agent_folder(self._agents, agent_id) / "scenarios"
        if not folder.is_dir():
            return []
        # A scenario's id is its file name, so the file can't disagree with it.
        return [{**read_json(p), "id": p.stem} for p in sorted(folder.glob("*.json"))]

    def save_scenario(self, agent_id: str, scenario: dict) -> str:
        """Store a scenario under an id made from its name, unique among the agent's; returns the id."""
        folder = agent_folder(self._agents, agent_id) / "scenarios"
        base = slug(scenario.get("name", "")) or "scenario"
        scenario_id, number = base, 1
        while (folder / f"{scenario_id}.json").exists():
            number += 1
            scenario_id = f"{base}-{number}"
        # The id is the file name, so it isn't stored inside.
        write_json(folder / f"{scenario_id}.json", {k: v for k, v in scenario.items() if k != "id"})
        return scenario_id

    def delete_scenario(self, agent_id: str, scenario_id: str) -> None:
        self._scenario_file(agent_id, scenario_id).unlink()

    def create_run(self, agent_id: str, run: dict) -> str:
        """Store a new run; returns its id, which sorts by time."""
        folder = agent_folder(self._agents, agent_id) / "runs"
        run_id = f"{datetime.now(timezone.utc):%Y-%m-%dT%H-%M-%S-%f}-{secrets.token_hex(2)}"
        write_json(folder / f"{run_id}.json", {**run, "id": run_id})
        return run_id

    def save_run(self, agent_id: str, run: dict) -> None:
        """Write a run's progress or result, under the id it was created with."""
        write_json(self._run_file(agent_id, run["id"]), run)

    def get_run(self, agent_id: str, run_id: str) -> dict:
        return read_json(self._run_file(agent_id, run_id))

    def list_runs(self, agent_id: str) -> list[dict]:
        """Every run of one agent, oldest first."""
        folder = agent_folder(self._agents, agent_id) / "runs"
        if not folder.is_dir():
            return []
        return [read_json(p) for p in sorted(folder.glob("*.json"))]

    def stop_unfinished_runs(self) -> None:
        """Mark every run still "running" as stopped, for a server that just started.

        A run is a task in the server process, so none survives a restart; without this,
        a run cut short would read as running forever.
        """
        # `glob("*/runs/*.json")` finds the run files of every agent folder.
        for path in sorted(self._agents.glob("*/runs/*.json")):
            run = read_json(path)
            if run.get("status") == "running":
                write_json(path, {**run, "status": "error", "error": "The server restarted before the run finished."})

    def _scenario_file(self, agent_id: str, scenario_id: str) -> Path:
        path = agent_folder(self._agents, agent_id) / "scenarios" / f"{scenario_id}.json"
        # Ids follow the agent id rules, so a request can't point outside the folder.
        if not AGENT_ID.fullmatch(scenario_id) or not path.is_file():
            raise UnknownScenarioError(scenario_id)
        return path

    def _run_file(self, agent_id: str, run_id: str) -> Path:
        path = agent_folder(self._agents, agent_id) / "runs" / f"{run_id}.json"
        # Run ids are times and hex, like call ids.
        if not RECORD_ID.fullmatch(run_id) or not path.is_file():
            raise UnknownRunError(run_id)
        return path
