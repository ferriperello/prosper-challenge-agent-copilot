#
# Generates the seeded production calls: each persona in scripts/personas.json calls the
# seeded `scheduler` (version 1) through a text call, played by the simulated caller, and
# the records go to backend/seed/agents/scheduler/calls/, replacing the batch there. Run
# by hand; it costs a few cents and takes about two minutes. We commit the batch we keep.
#
#   uv run python -m scripts.generate_calls     (from backend/, with OPENAI_API_KEY in .env)
#
# The calls run in order on one shared calendar, so later callers find fewer free slots,
# like a real week. Each record's times and id are then moved to working hours on the
# past five weekdays, keeping the call's length, and it's marked "source": "generated".
#

import asyncio
import os

# `random.Random(seed)` is a random generator that gives the same numbers for the same
# seed, so a batch's times don't change between runs of this script.
import random
import secrets
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from loguru import logger
from openai import AsyncOpenAI
from pydantic import BaseModel, TypeAdapter

from runtime import AgentChoice, TextCallError, run_text_call
from scenarios import Booking, Persona
from scenarios.caller import LLMCaller
from scenarios.runner import MAX_TURNS
from storage.files import read_json, write_json
from tools.scheduling import SlotCalendar, scheduling_tools

BACKEND = Path(__file__).parent.parent
AGENT = BACKEND / "seed" / "agents" / "scheduler"
VERSION = 1


class Slot(BaseModel):
    weekday: str
    hour: int


class Caller(BaseModel):
    """One persona of the batch, in the scenario format, with an optional appointment
    already on the calendar under their name."""

    persona: Persona
    goal: str
    booking: Optional[Slot] = None


async def generate(callers: list[Caller], client: AsyncOpenAI, model: str) -> list[dict]:
    """One record per caller, in order, all booking on one calendar."""
    graph = read_json(AGENT / "versions" / f"{VERSION}.json")
    choice = AgentChoice("scheduler", "latest", VERSION, graph)
    bookings = [
        # `Booking` checks the weekday and hour, as a scenario's calendar does.
        Booking(weekday=c.booking.weekday, hour=c.booking.hour, full_name=c.persona.name)
        for c in callers
        if c.booking
    ]
    calendar = SlotCalendar.week_from(date.today(), bookings=[(b.weekday, b.hour, b.full_name) for b in bookings])
    tools = scheduling_tools(calendar)
    records = []
    for caller in callers:
        llm_caller = LLMCaller(caller.persona, caller.goal, client, model)
        try:
            record = await run_text_call(choice, tools, llm_caller, max_turns=MAX_TURNS)
        except TextCallError as error:
            print(f"  {caller.persona.name}: the call broke ({error}); skipped")
            continue
        tool_calls = [f"{c['tool']}:{c['result'].get('status', 'returned')}" for c in record["tool_calls"]]
        print(f"  {caller.persona.name}: {' → '.join(record['nodes'])} | {record['ended_by']} | {tool_calls}")
        records.append(record)
    return records


def spread_over_past_week(records: list[dict], today: date, rng: random.Random) -> list[dict]:
    """Move each record to a random working-hours time on the past five weekdays, keeping
    its length, in the order given; give it the id `CallLog` would, and mark it generated."""
    days = []
    day = today - timedelta(days=1)
    while len(days) < 5:
        # `weekday()` counts Monday as 0, so 5 and 6 are the weekend.
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    days.reverse()
    # Random moments between 9:00 and 17:00, sorted so the records keep their order.
    moments = sorted(
        datetime.combine(rng.choice(days), time(9), tzinfo=timezone.utc) + timedelta(seconds=rng.randrange(8 * 3600))
        for _ in records
    )
    moved = []
    for record, started in zip(records, moments):
        length = datetime.fromisoformat(record["ended_at"]) - datetime.fromisoformat(record["started_at"])
        call_id = f"{started:%Y-%m-%dT%H-%M-%S-%f}-{secrets.token_hex(2)}"
        moved.append(
            {
                "id": call_id,
                "source": "generated",
                **record,
                "started_at": started.isoformat(timespec="seconds"),
                "ended_at": (started + length).isoformat(timespec="seconds"),
            }
        )
    return moved


def main() -> None:
    load_dotenv(BACKEND / ".env")
    # Only errors: Pipecat logs every frame otherwise.
    logger.remove()
    logger.add(lambda message: print(message, end=""), level="ERROR")
    callers = TypeAdapter(list[Caller]).validate_python(read_json(Path(__file__).parent / "personas.json"))
    model = os.environ.get("CALLER_MODEL", "gpt-5.4")
    print(f"{len(callers)} callers against scheduler version {VERSION}, caller model {model}:")
    records = asyncio.run(generate(callers, AsyncOpenAI(), model))
    folder = AGENT / "calls"
    # The batch replaces the one before; only generated calls live in the seed.
    for old in folder.glob("*.json"):
        old.unlink()
    for record in spread_over_past_week(records, date.today(), random.Random(len(records))):
        write_json(folder / f"{record['id']}.json", record)
    print(f"Wrote {len(records)} calls to {folder.relative_to(BACKEND)}.")


if __name__ == "__main__":
    main()
