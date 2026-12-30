#
# CallLog: one JSON record per finished call, under the agent the call ran.
#
#   <root>/agents/<agent id>/calls/<call id>.json
#
# The bot writes records; the editor and later the Copilot read them.
#

# `secrets` makes random values; `token_hex(2)` gives four random hex characters.
import secrets
from datetime import datetime, timezone
from pathlib import Path

from .agents import agent_folder
from .files import read_json, write_json


class UnknownCallError(LookupError):
    """Raised when an agent has no call with that id."""


class CallLog:
    """Call records as JSON files, grouped by agent."""

    def __init__(self, root: Path):
        # Calls live in the folder of the agent they ran.
        self._agents = root / "agents"

    def record(self, agent_id: str, call: dict) -> str:
        """Store one call record; returns its id, which sorts by time."""
        folder = agent_folder(self._agents, agent_id) / "calls"
        # UTC time to the microsecond, then a random suffix in case two calls end together.
        call_id = f"{datetime.now(timezone.utc):%Y-%m-%dT%H-%M-%S-%f}-{secrets.token_hex(2)}"
        # `{"id": ..., **call}` builds a new dict: the id first, then every key of `call`.
        write_json(folder / f"{call_id}.json", {"id": call_id, **call})
        return call_id

    def list_calls(self, agent_id: str) -> list[dict]:
        """Every call record of one agent, oldest first."""
        folder = agent_folder(self._agents, agent_id) / "calls"
        if not folder.is_dir():
            return []
        return [read_json(p) for p in sorted(folder.glob("*.json"))]

    def get_call(self, agent_id: str, call_id: str) -> dict:
        path = agent_folder(self._agents, agent_id) / "calls" / f"{call_id}.json"
        # Call ids are times and hex: letters, digits and dashes only, so a request
        # can't point outside the folder.
        if not all(c.isalnum() or c == "-" for c in call_id) or not path.is_file():
            raise UnknownCallError(call_id)
        return read_json(path)
