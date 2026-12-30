#
# Checks: expectations decided by code from the call record, the same every time.
# A check that names a node or tool the graph doesn't have fails with that reason,
# so a renamed node shows as a red scenario, not a crash.
#

from .models import NEVER_CALLED, Expectation, Verdict


def check(expectation: Expectation, record: dict, graph: dict) -> Verdict:
    """The verdict of one check on one call record of `graph`."""
    nodes: list[str] = record.get("nodes", [])
    known_nodes = {node["name"] for node in graph.get("nodes", [])}

    def verdict(passed: bool, reason: str) -> Verdict:
        return Verdict(expectation=expectation, passed=passed, reason=reason)

    if expectation.node is not None and expectation.node not in known_nodes:
        return verdict(False, f"The agent has no node '{expectation.node}'.")

    if expectation.check == "ends_in":
        last = nodes[-1] if nodes else None
        return verdict(last == expectation.node, f"The call ended in '{last}'.")
    if expectation.check == "visits":
        return verdict(expectation.node in nodes, f"The call went through {_path(nodes)}.")
    if expectation.check == "never_visits":
        return verdict(expectation.node not in nodes, f"The call went through {_path(nodes)}.")
    if expectation.check == "ended_by":
        ended_by = record.get("ended_by")
        return verdict(ended_by == expectation.value, f"The call was ended by: {ended_by}.")
    if expectation.check == "tool":
        return _tool(expectation, record, verdict)
    raise ValueError(f"not a check: {expectation}")


def _tool(expectation: Expectation, record: dict, verdict) -> Verdict:
    calls = [c for c in record.get("tool_calls", []) if c.get("tool") == expectation.tool]
    if expectation.status == NEVER_CALLED:
        return verdict(not calls, f"{expectation.tool} was called {len(calls)} time(s).")
    if not calls:
        return verdict(False, f"{expectation.tool} was never called.")
    status = calls[-1].get("result", {}).get("status")
    return verdict(status == expectation.status, f"{expectation.tool} last returned '{status}'.")


def _path(nodes: list[str]) -> str:
    return " → ".join(nodes) if nodes else "no node"
