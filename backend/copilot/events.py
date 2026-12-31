#
# A round's live feed. Every step is an event with an increasing id, so a browser
# that reconnects asks for what came after the last id it has.
#
# Text events come per token, as the reply is written. Events live in memory for
# the running round only: a reconnect replays them after its last id, and once the
# round ends the conversation file is the record. A restart stops a round anyway.
#

import asyncio
from collections.abc import AsyncIterator
from typing import Any, Literal

from pydantic import BaseModel

EventType = Literal[
    "text",  # a piece of the Copilot's reply, as it's written
    "tool_call",  # a tool it called, with its arguments
    "tool_result",  # what came back
    "edit",  # the proposal changed: its diff and issues
    "scenario_progress",  # calls done in a scenario run
    "proposal_ready",  # the Copilot proposed its change
    "round_done",  # the round ended; the conversation file has it all
    "error",  # the round failed
]

# The events after which a round has nothing more to say.
ENDINGS = ("round_done", "error")


class Event(BaseModel):
    id: int
    type: EventType
    data: dict[str, Any] = {}


class _Round:
    """One agent's latest round: its events so far, and a way to wait for the next."""

    def __init__(self, first_id: int):
        self.next_id = first_id
        self.events: list[Event] = []
        # A `Condition` lets followers sleep until `notify_all` wakes them.
        self.changed = asyncio.Condition()

    @property
    def ended(self) -> bool:
        return bool(self.events) and self.events[-1].type in ENDINGS


class RoundFeed:
    """The events of each agent's latest round, for the SSE route to replay and follow."""

    def __init__(self) -> None:
        self._rounds: dict[str, _Round] = {}

    def start(self, agent_id: str) -> None:
        """Begin a new round for the agent; its ids carry on from the last round's."""
        previous = self._rounds.get(agent_id)
        self._rounds[agent_id] = _Round(previous.next_id if previous else 1)

    async def publish(self, agent_id: str, type: EventType, data: dict[str, Any] | None = None) -> Event:
        round_ = self._rounds[agent_id]
        event = Event(id=round_.next_id, type=type, data=data or {})
        round_.next_id += 1
        # `async with` holds the condition's lock while changing what followers read.
        async with round_.changed:
            round_.events.append(event)
            round_.changed.notify_all()
        return event

    async def follow(self, agent_id: str, after: int | None = None) -> AsyncIterator[Event]:
        """Yield the latest round's events after `after`, then new ones as they come, until it ends.

        With no round in memory, such as after a restart, it yields nothing.
        """
        round_ = self._rounds.get(agent_id)
        if round_ is None:
            return
        sent = after or 0
        while True:
            async with round_.changed:
                # `wait_for` sleeps until the condition is true, waking on each `notify_all`.
                await round_.changed.wait_for(lambda: round_.ended or any(e.id > sent for e in round_.events))
                pending = [e for e in round_.events if e.id > sent]
            for event in pending:
                sent = event.id
                yield event
            if round_.ended and not any(e.id > sent for e in round_.events):
                return
