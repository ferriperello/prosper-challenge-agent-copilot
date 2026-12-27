#
# AgentStore: each agent's draft, its saved versions, and its canvas layout.
#
#   <root>/agents/<id>/draft.json        the autosaved draft, any state, even invalid
#   <root>/agents/<id>/versions/<n>.json saved versions, numbered from 1, never rewritten
#   <root>/agents/<id>/layout.json       node positions, outside the versions
#
# Drafts and versions use the agent JSON format, so AgentBuilder loads them as they are.
#

import re

# `unicodedata` gives Unicode character data; used here to strip accents from names.
import unicodedata
from pathlib import Path

from .files import read_json, write_json

# Ids are lowercase letters, digits and dashes, so an id can never point outside its folder.
AGENT_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


class UnknownAgentError(LookupError):
    """Raised when an agent id has no folder."""


class UnknownVersionError(LookupError):
    """Raised when an agent has no saved version with that number."""


def agent_folder(agents: Path, agent_id: str) -> Path:
    """The folder of an existing agent; raises UnknownAgentError otherwise."""
    folder = agents / agent_id
    if not AGENT_ID.fullmatch(agent_id) or not folder.is_dir():
        raise UnknownAgentError(agent_id)
    return folder


class AgentStore:
    """Agents as folders of JSON files under one root."""

    def __init__(self, root: Path):
        self._agents = root / "agents"

    def list_agents(self) -> list[str]:
        """Ids of every agent, sorted."""
        if not self._agents.is_dir():
            return []
        return sorted(p.name for p in self._agents.iterdir() if p.is_dir() and AGENT_ID.fullmatch(p.name))

    def create_agent(self, name: str, graph: dict) -> str:
        """Create an agent whose draft is `graph`; returns its new id."""
        # The id is a slug of the name, made unique with a number, and never changes.
        base = _slug(name) or "agent"
        agent_id, number = base, 1
        while (self._agents / agent_id).exists():
            number += 1
            agent_id = f"{base}-{number}"
        write_json(self._agents / agent_id / "draft.json", graph)
        return agent_id

    def get_draft(self, agent_id: str) -> dict:
        """The agent's draft, as stored, valid or not."""
        return read_json(agent_folder(self._agents, agent_id) / "draft.json")

    def save_draft(self, agent_id: str, graph: dict) -> None:
        """Replace the agent's draft."""
        write_json(agent_folder(self._agents, agent_id) / "draft.json", graph)

    def get_layout(self, agent_id: str) -> dict:
        """Node positions by node name; empty when nothing was ever saved."""
        path = agent_folder(self._agents, agent_id) / "layout.json"
        return read_json(path) if path.exists() else {}

    def save_layout(self, agent_id: str, layout: dict) -> None:
        """Replace the agent's layout."""
        write_json(agent_folder(self._agents, agent_id) / "layout.json", layout)

    def list_versions(self, agent_id: str) -> list[int]:
        """Numbers of the saved versions, ascending."""
        versions = agent_folder(self._agents, agent_id) / "versions"
        if not versions.is_dir():
            return []
        # `p.stem` is the file name without its extension: "3" for "3.json".
        return sorted(int(p.stem) for p in versions.glob("*.json") if p.stem.isdigit())

    def save_version(self, agent_id: str) -> int:
        """Copy the current draft into the next version number; returns that number."""
        # `xs[-1]` is the last item of a list; `a if cond else b` picks one of two values.
        existing = self.list_versions(agent_id)
        number = existing[-1] + 1 if existing else 1
        write_json(agent_folder(self._agents, agent_id) / "versions" / f"{number}.json", self.get_draft(agent_id))
        return number

    def get_version(self, agent_id: str, number: int) -> dict:
        """One saved version, exactly as it was saved."""
        path = agent_folder(self._agents, agent_id) / "versions" / f"{number}.json"
        if not path.exists():
            raise UnknownVersionError(f"{agent_id} v{number}")
        return read_json(path)


def _slug(name: str) -> str:
    """"Clínica Sant Joan" -> "clinica-sant-joan"."""
    # NFKD splits an accented letter into the letter plus the accent, and the
    # ASCII encode with "ignore" then drops the accent.
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
