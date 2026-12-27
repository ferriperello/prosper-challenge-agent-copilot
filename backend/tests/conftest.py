#
# Fixtures shared by every test file. pytest finds `conftest.py` on its own, and any test
# can ask for these fixtures by naming them as parameters.
#

from pathlib import Path

import pytest

from storage.files import read_json, write_json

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
