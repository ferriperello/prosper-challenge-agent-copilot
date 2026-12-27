#
# Scheduling tools over an in-memory calendar: check_availability and book_slot.
# The calendar is mock data standing in for a clinic's scheduling system. One
# instance is shared by every call in the process, so a slot booked in one call
# is taken in the next; it resets when the process restarts.
#

# `datetime` is the standard module for dates and times.
from datetime import date, datetime, time, timedelta

from agent_builder.tool import Tool


class SlotCalendar:
    """Bookable appointment slots; each slot can be booked once."""

    def __init__(self, slots: list[datetime]):
        # Booked slots map to the caller's name.
        self._bookings: dict[datetime, str] = {}
        self._slots = sorted(slots)

    # `@classmethod` makes a constructor-like method: it receives the class, not an instance.
    @classmethod
    def week_from(cls, start: date) -> "SlotCalendar":
        """Six slots a day (9-11 AM, 2-4 PM) on the five weekdays from `start`."""
        # One week, so a weekday name is never ambiguous.
        days = []
        day = start
        while len(days) < 5:
            # `weekday()` counts Monday as 0 and Sunday as 6.
            if day.weekday() < 5:
                days.append(day)
            day += timedelta(days=1)
        return cls([datetime.combine(d, time(hour)) for d in days for hour in SLOT_HOURS])

    def free_slots(self, weekday: str | None = None) -> list[datetime]:
        """Slots not yet booked, optionally only on one weekday ("monday" ... "friday")."""
        return [
            s
            for s in self._slots
            if s not in self._bookings and (weekday is None or _weekday_name(s) == weekday)
        ]

    def book(self, slot: datetime, full_name: str) -> bool:
        """Book a free slot for a caller; False when the slot is taken or doesn't exist."""
        if slot not in self._slots or slot in self._bookings:
            return False
        self._bookings[slot] = full_name
        return True


# Appointment start times each day: 9, 10 and 11 AM, and 2, 3 and 4 PM.
SLOT_HOURS = [9, 10, 11, 14, 15, 16]

# The id format a slot travels in, to the LLM and back, such as "2026-12-29T10:00".
SLOT_ID = "%Y-%m-%dT%H:%M"


def scheduling_tools(calendar: SlotCalendar) -> dict[str, Tool]:
    """The scheduling tools, by name, all working on the same calendar."""
    # `lambda args: ...` is a one-expression function with no name; each one here
    # captures `calendar`, so both tools work on the same calendar.
    tools = [
        Tool(
            name="check_availability",
            description="List free appointment slots, optionally only on one weekday.",
            run=lambda args: _check_availability(calendar, args),
            properties={
                "weekday": {
                    "type": "string",
                    "enum": ["monday", "tuesday", "wednesday", "thursday", "friday"],
                    "description": "Only list slots on this day.",
                }
            },
        ),
        Tool(
            name="book_slot",
            description="Book a free slot for the caller. Use a slot id from check_availability.",
            run=lambda args: _book_slot(calendar, args),
            properties={
                # Slots travel as ids like "2026-12-29T10:00".
                "slot": {"type": "string", "description": "The slot id, as check_availability returned it."},
                "full_name": {"type": "string", "description": "The caller's full name."},
            },
            required=["slot", "full_name"],
        ),
    ]
    # A dict comprehension builds a dict from `key: value` pairs.
    return {t.name: t for t in tools}


def _check_availability(calendar: SlotCalendar, args: dict) -> dict:
    """Result: {"slots": [{"id": ..., "label": "Tuesday, December 29 at 10 AM"}, ...]}."""
    slots = calendar.free_slots(args.get("weekday"))
    return {"slots": [{"id": s.strftime(SLOT_ID), "label": _label(s)} for s in slots]}


def _book_slot(calendar: SlotCalendar, args: dict) -> dict:
    """Result: {"status": "booked", ...} or {"status": "unavailable", ...}."""
    slot_id = args.get("slot", "")
    # `try`/`except` runs the `except` block when the `try` block raises that exception.
    try:
        slot = datetime.strptime(slot_id, SLOT_ID)
    except ValueError:
        return {"status": "unavailable", "message": f"'{slot_id}' is not a slot id. Use an id from check_availability."}
    if not calendar.book(slot, args.get("full_name", "")):
        return {"status": "unavailable", "message": "That slot is not free. Call check_availability again."}
    return {"status": "booked", "slot": slot_id, "label": _label(slot)}


def _label(slot: datetime) -> str:
    """How a slot is said aloud: "Tuesday, December 29 at 10 AM"."""
    # `%A` is the weekday name, `%B` the month name, `%p` AM or PM; `%I` is the hour on a 12-hour clock.
    return f"{slot:%A, %B} {slot.day} at {int(slot.strftime('%I'))} {slot:%p}"


def _weekday_name(slot: datetime) -> str:
    return slot.strftime("%A").lower()
