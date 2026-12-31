#
# FeedbackStore: issues flagged about an agent by the people who use it, like support
# tickets. The seed writes them; accepting a Copilot proposal marks the ones it addresses.
#
#   <root>/agents/<id>/feedback/<issue id>.json
#
# Files hold plain dicts; `calls.FlaggedIssue` gives them shape.
#

from pathlib import Path

from .agents import AGENT_ID, agent_folder
from .files import read_json, write_json


class UnknownIssueError(LookupError):
    """Raised when an agent has no flagged issue with that id."""


class FeedbackStore:
    """Flagged issues as JSON files under each agent."""

    def __init__(self, root: Path):
        self._agents = root / "agents"

    def list_feedback(self, agent_id: str) -> list[dict]:
        """Every flagged issue of one agent, oldest first."""
        folder = agent_folder(self._agents, agent_id) / "feedback"
        if not folder.is_dir():
            return []
        # An issue's id is its file name, so the file can't disagree with it.
        issues = [{**read_json(p), "id": p.stem} for p in folder.glob("*.json")]
        return sorted(issues, key=lambda issue: issue["created_at"])

    def mark_addressed(self, agent_id: str, issue_id: str, addressed: dict) -> None:
        """Record on the issue that an accepted proposal fixed it."""
        path = agent_folder(self._agents, agent_id) / "feedback" / f"{issue_id}.json"
        # Ids follow the agent id rules, so an id can't point outside the folder.
        if not AGENT_ID.fullmatch(issue_id) or not path.is_file():
            raise UnknownIssueError(issue_id)
        write_json(path, {**read_json(path), "addressed": addressed})
