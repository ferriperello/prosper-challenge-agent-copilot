#
# ConversationStore: the Copilot's conversations with each agent.
#
#   <root>/agents/<id>/conversations/<conversation id>.json
#
# Ids sort by time, so the current conversation is the newest file. "New
# conversation" writes a new file and keeps the old ones. Files hold plain dicts;
# `copilot.Conversation` gives them shape.
#

import secrets
from datetime import datetime, timezone
from pathlib import Path

from .agents import agent_folder
from .files import read_json, write_json


class ConversationStore:
    def __init__(self, root: Path):
        self._agents = root / "agents"

    def current(self, agent_id: str) -> dict | None:
        """The agent's newest conversation, or None before the first."""
        folder = agent_folder(self._agents, agent_id) / "conversations"
        files = sorted(folder.glob("*.json")) if folder.is_dir() else []
        return read_json(files[-1]) if files else None

    def start_new(self, agent_id: str) -> dict:
        """Create an empty conversation, which becomes the current one."""
        now = datetime.now(timezone.utc)
        conversation = {
            "id": f"{now:%Y-%m-%dT%H-%M-%S-%f}-{secrets.token_hex(2)}",
            "agent_id": agent_id,
            "started_at": now.isoformat(),
        }
        self.save(agent_id, conversation)
        return conversation

    def save(self, agent_id: str, conversation: dict) -> None:
        folder = agent_folder(self._agents, agent_id) / "conversations"
        write_json(folder / f"{conversation['id']}.json", conversation)
