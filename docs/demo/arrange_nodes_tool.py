# The block a developer pastes during the demo, to give the Copilot a tool it lacks:
# `arrange_nodes`, which places the cards on a grid on the canvas, one cell per node.
#
# Where: in backend/copilot/tools.py, inside `CopilotTools.__init__`, on the line right
# after `self._register_scenarios()`. Paste every line below this header as it is: the
# block is already indented to sit inside `__init__`. Then restart the backend, which
# doesn't reload code.
#
# It changes nothing in the graph. It writes positions into the proposal's `layout`, so
# the cards move on the canvas for review, and Accept saves them.

        # DEMO ONLY: take this block out after the demo with `git restore backend/copilot/tools.py`.
        # A function defined inside `__init__` is a closure: it can use `self` without
        # taking it as an argument. `async def` lets the round's event loop run it.
        async def arrange_nodes(cells: list[dict]) -> dict:
            proposal = self.conversation.open_proposal(draft_of(self.deps.agents, self.agent_id))
            names = {node.name for node in proposal.graph.nodes}
            unknown = [cell["node"] for cell in cells if cell["node"] not in names]
            if unknown:
                raise ToolError(f"Unknown nodes: {unknown}. The nodes are: {sorted(names)}.")
            # A set keeps one of each (column, row) pair, so a shorter set means two
            # nodes were sent to the same cell.
            spots = [(cell["column"], cell["row"]) for cell in cells]
            if len(set(spots)) < len(spots):
                raise ToolError("Two nodes share a cell: give each node its own column and row.")
            # A card is 240 wide and 96 tall; a cell adds room for the edges between.
            # Column 0 starts one cell in, so the canvas's Start marker stays clear.
            # A dict comprehension: one `{x, y}` per node, keyed by its name.
            positions = {cell["node"]: {"x": 320.0 + cell["column"] * 320.0, "y": cell["row"] * 176.0} for cell in cells}
            # The canvas's Start and End markers (96 by 36) follow the cards: Start one column
            # left of the initial node, End one column right of the rightmost card, both
            # level with the initial node. The editor keeps their positions in the layout
            # under `__start` and `__end`. `max` with a generator walks the placed cards.
            # `{**a, **b}` merges two dicts, b winning: the cards moved earlier and now.
            placed = {**proposal.layout, **positions}
            first = placed.get(proposal.graph.initial_node)
            if first:
                right = max(spot["x"] for name, spot in placed.items() if name in names)
                level = first["y"] + (96 - 36) / 2
                positions["__start"] = {"x": first["x"] - 320.0 + (240 - 96) / 2, "y": level}
                positions["__end"] = {"x": right + 320.0 + (240 - 96) / 2, "y": level}
            proposal.move_cards(positions)
            # The same live event an edit sends, so the canvas shows the new places now.
            changes = proposal.diff().model_dump(exclude_defaults=True)
            await self.publish("edit", {"diff": changes, "issues": _issues(proposal.issues(self._tool_names))})
            return {"moved": len(cells)}

        cell = {
            "type": "object",
            "properties": {
                "node": {"type": "string"},
                "column": {"type": "integer", "minimum": 0, "description": "Left to right, from 0."},
                "row": {"type": "integer", "minimum": 0, "description": "Top to bottom, from 0."},
            },
            "required": ["node", "column", "row"],
        }
        self._register(
            "arrange_nodes",
            "Place the agent's cards on a grid on the canvas: each node in its own cell, by column "
            "and row. Cells can stay empty, so any grid shape works, such as a tree that branches "
            "to the right. Nodes left out keep their place. Moves cards only; the graph stays as it "
            "is. The Start and End markers follow on their own. The move lands in the proposal, "
            "for the user to review.",
            _object({"cells": {"type": "array", "items": cell}}, required=["cells"]),
            arrange_nodes,
        )
