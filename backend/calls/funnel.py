#
# The funnel: over an agent's calls, how many reached each node, took each step,
# ended where, and got which answer from each tool. Pure code over call records,
# shared by the API route, the Copilot's `call_stats` tool and the canvas overlay.
#

# `Counter` is a dict that counts: `counter[key] += 1` works for a key not seen yet,
# and `update(items)` adds one per item.
from collections import Counter
from typing import Optional

from pydantic import BaseModel

# How a step between two nodes is written, such as "offer_times → confirm".
STEP = "{} → {}"


class Funnel(BaseModel):
    """Counts over a set of calls."""

    calls: int
    # Calls that entered each node at least once.
    nodes: dict[str, int]
    # Calls that went from one node straight to another, keyed "offer_times → confirm":
    # pairs of neighbours in a record's `nodes`, so every record counts, old or new.
    steps: dict[str, int]
    # Calls whose last node was each node.
    last_nodes: dict[str, int]
    # How calls ended; "unknown" for records written before calls said so.
    ended_by: dict[str, int]
    # Per tool, how many times it answered with each result status, such as
    # {"book_slot": {"booked": 9, "unavailable": 2}}; "returned" for a result with no status.
    tools: dict[str, dict[str, int]]


# Production calls only (target "latest"), so test calls on the draft never count; all
# versions, or the one `version` names.
def funnel(records: list[dict], version: Optional[int] = None) -> Funnel:
    production = [
        r for r in records if r.get("target") == "latest" and (version is None or r.get("version") == version)
    ]
    nodes: Counter = Counter()
    steps: Counter = Counter()
    last_nodes: Counter = Counter()
    ended_by: Counter = Counter()
    tools: dict[str, Counter] = {}
    for record in production:
        visited = record.get("nodes", [])
        # A `set` holds each item once, so a node entered twice in one call counts once.
        nodes.update(set(visited))
        # `zip(a, a[1:])` pairs each item with the next one.
        steps.update({STEP.format(a, b) for a, b in zip(visited, visited[1:])})
        if visited:
            last_nodes[visited[-1]] += 1
        ended_by[record.get("ended_by") or "unknown"] += 1
        for call in record.get("tool_calls", []):
            status = call.get("result", {}).get("status", "returned")
            # `setdefault` returns the key's value, adding the default first if missing.
            tools.setdefault(call["tool"], Counter())[status] += 1
    return Funnel(
        calls=len(production),
        nodes=dict(nodes),
        steps=dict(steps),
        last_nodes=dict(last_nodes),
        ended_by=dict(ended_by),
        tools={tool: dict(counts) for tool, counts in tools.items()},
    )
