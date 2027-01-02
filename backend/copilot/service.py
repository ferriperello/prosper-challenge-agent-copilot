#
# The Copilot as the API uses it: one current conversation per agent, rounds run
# as background tasks, and the proposal's Accept, Discard and New conversation.
#

import asyncio
from datetime import datetime, timezone

from openai import AsyncOpenAI

from api.models import AgentGraph
from agent_builder import has_errors
from storage import ConversationStore

from .conversation import Conversation, Turn
from .events import EventType, RoundFeed
from .loop import run_round
from .tools import CopilotDeps, CopilotTools
from .working_copy import WorkingCopy


class RoundRunning(Exception):
    """The Copilot is still working on the last message."""


class NoProposal(Exception):
    """There is no proposal to accept or discard."""


class DraftChanged(Exception):
    """The draft changed since the proposal was made from it, so accepting would lose those edits."""


class ProposalHasErrors(Exception):
    """The proposal's graph has errors, so it can't become the draft."""


class IssueGone(Exception):
    """A flagged issue the proposal addresses no longer exists."""


class CopilotService:
    """The Copilot's conversations, rounds and proposals, for every agent."""

    def __init__(
        self,
        deps: CopilotDeps,
        conversations: ConversationStore,
        feed: RoundFeed,
        client: AsyncOpenAI,
        model: str,
    ):
        self.deps = deps
        self.conversations = conversations
        self.feed = feed
        self.client = client
        self.model = model
        # Running rounds by agent. asyncio holds only a weak reference to a task, so one
        # nobody refers to could be garbage collected mid-round.
        self._running: dict[str, asyncio.Task] = {}

    def current(self, agent_id: str) -> Conversation:
        """The agent's current conversation, started on first use."""
        stored = self.conversations.current(agent_id) or self.conversations.start_new(agent_id)
        conversation = Conversation.model_validate(stored)
        # A round marked running with no task here was stopped by a restart.
        if conversation.status == "running" and agent_id not in self._running:
            conversation.status = "error"
        return conversation

    async def send(self, agent_id: str, message: str) -> Conversation:
        """Add your message and start a round on it, in the background."""
        self._refuse_while_running(agent_id)
        conversation = self.current(agent_id)
        conversation.turns.append(Turn(role="user", text=message, at=_now()))
        conversation.status = "running"
        self._save(agent_id, conversation)
        self.feed.start(agent_id)
        task = asyncio.create_task(self._round(agent_id, conversation, message))
        self._running[agent_id] = task
        task.add_done_callback(lambda _: self._running.pop(agent_id, None))
        return conversation

    async def wait(self, agent_id: str) -> None:
        """Wait for the agent's running round to end, if there is one; for tests and scripts."""
        task = self._running.get(agent_id)
        if task:
            await task

    def accept(self, agent_id: str) -> Conversation:
        """Put the proposal in the draft and its card positions in the layout, save its scenarios,
        and mark the issues it addresses."""
        self._refuse_while_running(agent_id)
        conversation = self.current(agent_id)
        proposal = conversation.proposal
        if proposal is None:
            raise NoProposal()
        draft = AgentGraph.model_validate(self.deps.agents.get_draft(agent_id))
        if draft.model_dump(exclude_none=True) != proposal.base.model_dump(exclude_none=True):
            raise DraftChanged()
        # Every check runs before the first write, so Accept never stops half done.
        if has_errors(WorkingCopy(proposal.graph, self.deps.catalog.keys()).issues()):
            raise ProposalHasErrors()
        known = {issue["id"] for issue in self.deps.feedback.list_feedback(agent_id)}
        if any(issue_id not in known for issue_id in proposal.addresses):
            raise IssueGone()
        self.deps.agents.save_draft(agent_id, proposal.graph.model_dump(exclude_none=True))
        if proposal.layout:
            # Only the cards it moved: every other position stays as the editor left it.
            self.deps.agents.save_layout(agent_id, {**self.deps.agents.get_layout(agent_id), **proposal.layout})
        for scenario in proposal.scenarios:
            self.deps.scenarios.save_scenario(agent_id, scenario)
        addressed = {"at": _now(), "conversation": conversation.id, "summary": proposal.summary or ""}
        for issue_id in proposal.addresses:
            self.deps.feedback.mark_addressed(agent_id, issue_id, addressed)
        conversation.proposal = None
        self._save(agent_id, conversation)
        return conversation

    def discard(self, agent_id: str) -> Conversation:
        self._refuse_while_running(agent_id)
        conversation = self.current(agent_id)
        if conversation.proposal is None:
            raise NoProposal()
        conversation.proposal = None
        self._save(agent_id, conversation)
        return conversation

    def start_new(self, agent_id: str) -> Conversation:
        """A new, empty conversation; the old one, and any proposal in it, stay on disk."""
        self._refuse_while_running(agent_id)
        return Conversation.model_validate(self.conversations.start_new(agent_id))

    async def _round(self, agent_id: str, conversation: Conversation, message: str) -> None:
        async def publish(type: EventType, data: dict) -> None:
            await self.feed.publish(agent_id, type, data)

        tools = CopilotTools(agent_id, conversation, self.deps, publish)
        try:
            await run_round(
                conversation,
                message,
                self.client,
                self.model,
                tools,
                publish,
                save=lambda: self._save(agent_id, conversation),
            )
            conversation.status = "idle"
            self._save(agent_id, conversation)
            await publish("round_done", {})
        # Any failure ends the round visibly instead of leaving it "running".
        except Exception as error:
            conversation.status = "error"
            conversation.turns.append(Turn(role="assistant", text=f"The round failed: {error}", at=_now()))
            self._save(agent_id, conversation)
            await publish("error", {"message": str(error) or type(error).__name__})

    def _refuse_while_running(self, agent_id: str) -> None:
        if agent_id in self._running:
            raise RoundRunning()

    def _save(self, agent_id: str, conversation: Conversation) -> None:
        self.conversations.save(agent_id, conversation.model_dump(mode="json"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
