#
# Scheduling tools over an in-memory calendar: check_availability and book_slot to
# book, find_booking and cancel_booking to cancel.
# The calendar is mock data standing in for a clinic's scheduling system. Voice
# calls share one instance, so a slot booked in one call is taken in the next; it
# resets when the process restarts. Each scenario run gets a calendar of its own.
#

# `datetime` is the standard module for dates and times.
from datetime import date, datetime, time, timedelta
from typing import Iterable

from agent_builder.tool import Tool


# Who holds the slots a test calendar books in advance or takes during a call.
OTHER_CALLER = "another caller"


class SlotCalendar:
    """Bookable appointment slots; each slot can be booked once.

    Three options set up a calendar for a test:
    - `free_slots`: only the first N slots stay free, the rest are booked already;
      0 means none is left.
    - `taken_during_call`: the first N booking attempts find their slot just taken by
      someone else, as when several agents book at once. The slot leaves the free list.
    - `bookings`: appointments already made, by slot and name, such as the caller's own.
    """

    def __init__(
        self,
        slots: list[datetime],
        free_slots: int | None = None,
        taken_during_call: int = 0,
        bookings: dict[datetime, str] | None = None,
    ):
        # Booked slots map to the caller's name.
        self._bookings: dict[datetime, str] = {}
        self._slots = sorted(slots)
        if free_slots is not None:
            # A slice `[n:]` is every item from position n on.
            for slot in self._slots[free_slots:]:
                self._bookings[slot] = OTHER_CALLER
        # `or {}` stands in an empty dict when `bookings` is None.
        for slot, full_name in (bookings or {}).items():
            if slot not in self._slots:
                raise ValueError(f"{slot} is not a slot on this calendar")
            self._bookings[slot] = full_name
        self._taken_during_call = taken_during_call

    # `@classmethod` makes a constructor-like method: it receives the class, not an instance.
    @classmethod
    def week_from(
        cls,
        start: date,
        free_slots: int | None = None,
        taken_during_call: int = 0,
        bookings: Iterable[tuple[str, int, str]] = (),
    ) -> "SlotCalendar":
        """Six slots a day (9-11 AM, 2-4 PM) on the five weekdays from `start`.

        `free_slots` and `taken_during_call` are the test options described on the class.
        `bookings` are given as (weekday, hour, full_name), such as ("thursday", 10,
        "David Kim"), since the week's dates move with `start`.
        """
        # One week, so a weekday name is never ambiguous.
        days = []
        day = start
        while len(days) < 5:
            # `weekday()` counts Monday as 0 and Sunday as 6.
            if day.weekday() < 5:
                days.append(day)
            day += timedelta(days=1)
        slots = [datetime.combine(d, time(hour)) for d in days for hour in SLOT_HOURS]
        by_weekday = {_weekday_name(datetime.combine(d, time())): d for d in days}
        booked = {}
        for weekday, hour, full_name in bookings:
            if weekday not in by_weekday or hour not in SLOT_HOURS:
                raise ValueError(f"no slot on {weekday} at {hour}:00")
            booked[datetime.combine(by_weekday[weekday], time(hour))] = full_name
        return cls(slots, free_slots, taken_during_call, booked)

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
        if self._taken_during_call > 0:
            # Someone else got there first, between checking and booking.
            self._taken_during_call -= 1
            self._bookings[slot] = OTHER_CALLER
            return False
        self._bookings[slot] = full_name
        return True

    def bookings_of(self, full_name: str) -> list[datetime]:
        """The slots booked under a name, in time order. Case and spacing don't matter."""
        return [s for s in self._slots if _same_name(self._bookings.get(s), full_name)]

    def cancel(self, slot: datetime, full_name: str) -> bool:
        """Free a slot booked under that name; False when it isn't, so a caller can
        never cancel someone else's appointment."""
        if not _same_name(self._bookings.get(slot), full_name):
            return False
        del self._bookings[slot]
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
        Tool(
            name="find_booking",
            description="List the appointments booked under the caller's full name.",
            run=lambda args: _find_booking(calendar, args),
            properties={"full_name": {"type": "string", "description": "The caller's full name."}},
            required=["full_name"],
        ),
        Tool(
            name="cancel_booking",
            description="Cancel one of the caller's appointments. Use a slot id from find_booking.",
            run=lambda args: _cancel_booking(calendar, args),
            properties={
                "slot": {"type": "string", "description": "The slot id, as find_booking returned it."},
                "full_name": {"type": "string", "description": "The caller's full name, as booked."},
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


def _find_booking(calendar: SlotCalendar, args: dict) -> dict:
    """Result: {"bookings": [{"id": ..., "label": ...}, ...]}, empty when none."""
    slots = calendar.bookings_of(args.get("full_name", ""))
    return {"bookings": [{"id": s.strftime(SLOT_ID), "label": _label(s)} for s in slots]}


def _cancel_booking(calendar: SlotCalendar, args: dict) -> dict:
    """Result: {"status": "cancelled", ...} or {"status": "not_found", ...}."""
    slot_id = args.get("slot", "")
    try:
        slot = datetime.strptime(slot_id, SLOT_ID)
    except ValueError:
        return {"status": "not_found", "message": f"'{slot_id}' is not a slot id. Use an id from find_booking."}
    if not calendar.cancel(slot, args.get("full_name", "")):
        return {"status": "not_found", "message": "No appointment in that slot under that name. Call find_booking."}
    return {"status": "cancelled", "slot": slot_id, "label": _label(slot)}


def _same_name(booked: str | None, full_name: str) -> bool:
    """Whether a booking's name is this caller's, ignoring case and extra spaces."""
    # `" ".join(text.split())` collapses any run of spaces into one.
    def normal(name: str) -> str:
        return " ".join(name.split()).casefold()

    return booked is not None and normal(booked) == normal(full_name)


def _label(slot: datetime) -> str:
    """How a slot is said aloud: "Tuesday, December 29 at 10 AM"."""
    # `%A` is the weekday name, `%B` the month name, `%p` AM or PM; `%I` is the hour on a 12-hour clock.
    return f"{slot:%A, %B} {slot.day} at {int(slot.strftime('%I'))} {slot:%p}"


def _weekday_name(slot: datetime) -> str:
    return slot.strftime("%A").lower()
