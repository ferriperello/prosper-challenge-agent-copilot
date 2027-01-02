#
# Fixtures shared by every test file. pytest finds `conftest.py` on its own, and any test
# can ask for these fixtures by naming them as parameters.
#

from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from copilot import CopilotDeps
from copilot_script import passing
from scenarios import ScenarioRunner, ScenarioRuns
from storage import AgentStore, CallLog, FeedbackStore, ScenarioStore, seed_if_empty
from storage.files import read_json, write_json
from tools.scheduling import SlotCalendar, scheduling_tools

EXAMPLE_FLOW = Path(__file__).parent.parent / "example_flow.json"


@pytest.fixture
def data(tmp_path) -> Path:
    """A data folder holding the `scheduler` agent: a draft and version 1, both the example flow.

    Built from `example_flow.json`, never from the app's data folder, so using the app
    can't change what the tests start from.
    """
    # `tmp_path` is a pytest fixture: a fresh empty folder for each test.
    folder = tmp_path / "data"
    example = read_json(EXAMPLE_FLOW)
    write_json(folder / "agents" / "scheduler" / "draft.json", example)
    write_json(folder / "agents" / "scheduler" / "versions" / "1.json", example)
    return folder

# ---- the Copilot's world: the whole seed, and its dependencies -------------------------


@pytest.fixture
def root(tmp_path) -> Path:
    """A data folder holding the whole seed: the scheduler, its calls, scenarios and flagged issues."""
    seed_if_empty(tmp_path, Path(__file__).parent.parent / "seed")
    return tmp_path


@pytest.fixture
def runner() -> MagicMock:
    """A scenario runner whose runs all pass, with no call made."""
    runner = MagicMock(spec=ScenarioRunner)
    runner.run = MagicMock(side_effect=passing)
    return runner


@pytest.fixture
def deps(root, runner):
    """What the Copilot's tools use, over `root`, with `runner` under its scenario runs."""
    return CopilotDeps(
        agents=AgentStore(root),
        calls=CallLog(root),
        feedback=FeedbackStore(root),
        scenarios=ScenarioStore(root),
        runs=ScenarioRuns(ScenarioStore(root), runner),
        catalog=scheduling_tools(SlotCalendar.week_from(date(2026, 12, 28))),
    )
