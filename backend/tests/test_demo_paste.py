#
# The demo's pasted tool, `docs/demo/arrange_nodes_tool.py`, checked the way the demo
# uses it: pasted into a copy of `copilot/tools.py` after the line its header names.
# The repo never ships it inside `tools.py`; this test keeps the block and that line
# working as the code changes.
#

import asyncio
import types
from pathlib import Path
from unittest.mock import AsyncMock

from copilot import tools
from copilot.conversation import Conversation

BLOCK_FILE = Path(__file__).parent.parent.parent / "docs" / "demo" / "arrange_nodes_tool.py"
ANCHOR = "        self._register_scenarios()\n"


def pasted_tools_module() -> types.ModuleType:
    """`copilot/tools.py` with the block pasted after the anchor, loaded as a new module."""
    source = Path(tools.__file__).read_text()
    assert "arrange_nodes" not in source, "take the demo's block out: git restore backend/copilot/tools.py"
    assert source.count(ANCHOR) == 1, "the line the demo pastes after has moved or changed"
    lines = BLOCK_FILE.read_text().splitlines(keepends=True)
    # The block is every line from the first indented one; above it is the header.
    start = next(i for i, line in enumerate(lines) if line.startswith("        "))
    patched = source.replace(ANCHOR, ANCHOR + "".join(lines[start:]))
    module = types.ModuleType("copilot.pasted_tools")
    # `__package__` makes the copy's relative imports (`from .edits import …`) resolve
    # inside the `copilot` package, as the real file's do.
    module.__package__ = "copilot"
    # `exec` runs the source with `module.__dict__` as its globals, filling the module.
    exec(compile(patched, "tools.py with the pasted block", "exec"), module.__dict__)
    return module


def pasted_tools(deps):
    conversation = Conversation(id="c", agent_id="scheduler", started_at="2026-12-31T10:00:00Z")
    publish = AsyncMock()
    return pasted_tools_module().CopilotTools("scheduler", conversation, deps, publish), publish


def test_the_pasted_block_places_each_card_in_its_cell_without_touching_the_graph(deps):
    copilot_tools, publish = pasted_tools(deps)
    assert "arrange_nodes" in [schema["name"] for schema in copilot_tools.schemas()]

    # A tree that grows to the right: greeting level with the path it leads to.
    cells = [
        {"node": "greeting", "column": 0, "row": 0},
        {"node": "collect_details", "column": 1, "row": 0},
        {"node": "offer_times", "column": 2, "row": 0},
        {"node": "confirm", "column": 3, "row": 0},
    ]
    result = asyncio.run(copilot_tools.call("arrange_nodes", {"cells": cells}))

    assert result == {"moved": 4}
    proposal = copilot_tools.conversation.proposal
    assert proposal.layout == {
        "greeting": {"x": 320, "y": 0},
        "collect_details": {"x": 640, "y": 0},
        "offer_times": {"x": 960, "y": 0},
        "confirm": {"x": 1280, "y": 0},
        # The markers follow: Start left of greeting, End right of the last card.
        "__start": {"x": 72, "y": 30},
        "__end": {"x": 1672, "y": 30},
    }
    assert proposal.graph == proposal.base
    publish.assert_awaited_once()
    assert publish.await_args.args[0] == "edit"


def test_the_pasted_block_refuses_a_node_the_agent_lacks(deps):
    copilot_tools, _ = pasted_tools(deps)
    result = asyncio.run(
        copilot_tools.call("arrange_nodes", {"cells": [{"node": "cancel_booking", "column": 0, "row": 0}]})
    )
    assert "cancel_booking" in result["error"]


def test_the_pasted_block_refuses_two_nodes_in_one_cell(deps):
    copilot_tools, _ = pasted_tools(deps)
    cells = [{"node": "greeting", "column": 0, "row": 0}, {"node": "confirm", "column": 0, "row": 0}]
    result = asyncio.run(copilot_tools.call("arrange_nodes", {"cells": cells}))
    assert "share a cell" in result["error"]
