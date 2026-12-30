#
# FeedbackStore: issues flagged about an agent by the people who use it, like support
# tickets. Only the seed writes them for now.
#
#   <root>/agents/<id>/feedback/<issue id>.json
#
# Files hold plain dicts; `calls.FlaggedIssue` gives them shape.
#

from pathlib import Path

from .agents import agent_folder
from .files import read_json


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
