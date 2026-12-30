#
# Tests for the scheduling calendar, its tools, and how the builder runs a tool.
#

# `asyncio` is the standard module for running `async` functions; `asyncio.run`
# runs one to completion from ordinary code.
import asyncio
import json
from datetime import date, datetime
from pathlib import Path

import pytest

from agent_builder import AgentBuilder
from tools.scheduling import SlotCalendar, scheduling_tools

MONDAY = date(2026, 12, 28)


@pytest.fixture
def calendar() -> SlotCalendar:
    return SlotCalendar.week_from(MONDAY)


@pytest.fixture
def tools(calendar):
    return scheduling_tools(calendar)


# ---- calendar ---------------------------------------------------------------


def test_week_has_six_slots_on_each_of_five_weekdays(calendar):
    slots = calendar.free_slots()
    assert len(slots) == 30
    assert slots[0] == datetime(2026, 12, 28, 9)
    assert slots[-1] == datetime(2027, 1, 1, 16)


def test_week_from_a_saturday_starts_on_monday():
    slots = SlotCalendar.week_from(date(2026, 12, 26)).free_slots()
    assert slots[0] == datetime(2026, 12, 28, 9)


def test_free_slots_on_one_weekday(calendar):
    assert calendar.free_slots("tuesday") == [
        datetime(2026, 12, 29, hour) for hour in (9, 10, 11, 14, 15, 16)
    ]


def test_a_slot_is_booked_only_once(calendar):
    slot = datetime(2026, 12, 29, 10)
    assert calendar.book(slot, "Ana Puig")
    assert not calendar.book(slot, "Jordi Vila")
    assert slot not in calendar.free_slots()


def test_a_slot_outside_the_week_cannot_be_booked(calendar):
    assert not calendar.book(datetime(2026, 12, 29, 12), "Ana Puig")


def test_existing_bookings_are_placed_by_weekday_and_hour():
    calendar = SlotCalendar.week_from(MONDAY, bookings=[("thursday", 10, "David Kim")])
    assert calendar.bookings_of("David Kim") == [datetime(2026, 12, 31, 10)]
    assert datetime(2026, 12, 31, 10) not in calendar.free_slots()


@pytest.mark.parametrize("weekday, hour", [("saturday", 10), ("thursday", 12)])
def test_a_booking_outside_the_slots_is_refused(weekday, hour):
    with pytest.raises(ValueError):
        SlotCalendar.week_from(MONDAY, bookings=[(weekday, hour, "David Kim")])


def test_a_booking_is_found_and_cancelled_by_name_ignoring_case_and_spaces(calendar):
    calendar.book(datetime(2026, 12, 31, 10), "David Kim")
    assert calendar.bookings_of(" david  KIM ") == [datetime(2026, 12, 31, 10)]
    assert calendar.cancel(datetime(2026, 12, 31, 10), "david kim")
    assert calendar.bookings_of("David Kim") == []
    assert datetime(2026, 12, 31, 10) in calendar.free_slots()


def test_nobody_cancels_someone_elses_booking(calendar):
    calendar.book(datetime(2026, 12, 31, 10), "David Kim")
    assert not calendar.cancel(datetime(2026, 12, 31, 10), "Ana Torres")
    assert not calendar.cancel(datetime(2026, 12, 31, 11), "David Kim")
    assert calendar.bookings_of("David Kim") == [datetime(2026, 12, 31, 10)]


# ---- tools ------------------------------------------------------------------


def test_free_slots_keeps_only_the_first_slots_free():
    calendar = SlotCalendar.week_from(MONDAY, free_slots=2)
    assert calendar.free_slots() == [datetime(2026, 12, 28, 9), datetime(2026, 12, 28, 10)]
    # The others are taken, so they can't be booked.
    assert not calendar.book(datetime(2026, 12, 29, 9), "Ana Torres")


def test_no_free_slots_means_the_week_is_full():
    calendar = SlotCalendar.week_from(MONDAY, free_slots=0)
    assert calendar.free_slots() == []
    result = scheduling_tools(calendar)["check_availability"].run({})
    assert result == {"slots": []}


def test_a_slot_taken_during_the_call_fails_the_first_booking_only():
    calendar = SlotCalendar.week_from(MONDAY, taken_during_call=1)
    book_slot = scheduling_tools(calendar)["book_slot"]

    first = book_slot.run({"slot": "2026-12-29T10:00", "full_name": "Ana Torres"})
    assert first["status"] == "unavailable"
    # Someone else holds it now, so it's no longer offered.
    assert datetime(2026, 12, 29, 10) not in calendar.free_slots()

    second = book_slot.run({"slot": "2026-12-29T11:00", "full_name": "Ana Torres"})
    assert second["status"] == "booked"


def test_check_availability_gives_ids_and_spoken_labels(tools):
    result = tools["check_availability"].run({"weekday": "thursday"})
    assert result["slots"][0] == {"id": "2026-12-31T09:00", "label": "Thursday, December 31 at 9 AM"}
    assert result["slots"][3] == {"id": "2026-12-31T14:00", "label": "Thursday, December 31 at 2 PM"}


def test_book_slot_then_the_slot_is_gone(tools):
    booked = tools["book_slot"].run({"slot": "2026-12-29T10:00", "full_name": "Ana Puig"})
    assert booked == {"status": "booked", "slot": "2026-12-29T10:00", "label": "Tuesday, December 29 at 10 AM"}
    ids = [s["id"] for s in tools["check_availability"].run({"weekday": "tuesday"})["slots"]]
    assert "2026-12-29T10:00" not in ids


def test_book_slot_taken(tools):
    tools["book_slot"].run({"slot": "2026-12-29T10:00", "full_name": "Ana Puig"})
    again = tools["book_slot"].run({"slot": "2026-12-29T10:00", "full_name": "Jordi Vila"})
    assert again["status"] == "unavailable"


def test_book_slot_with_a_label_instead_of_an_id(tools):
    result = tools["book_slot"].run({"slot": "Tuesday 10 AM", "full_name": "Ana Puig"})
    assert result["status"] == "unavailable"
    assert "not a slot id" in result["message"]


# ---- builder ----------------------------------------------------------------


def test_builder_runs_a_tool_and_stays_in_the_node(tools):
    agent = json.loads((Path(__file__).parent.parent / "example_flow.json").read_text())
    builder = AgentBuilder.from_dict(agent, tools)
    offer_times = builder._make_node(builder._nodes_by_name["offer_times"])
    book_slot = next(f for f in offer_times["functions"] if f.name == "book_slot")

    result, next_node = asyncio.run(book_slot.handler({"slot": "2026-12-29T10:00", "full_name": "Ana Puig"}, None))

    assert result["status"] == "booked"
    assert next_node is None


def test_find_booking_then_cancel_booking():
    tools = scheduling_tools(SlotCalendar.week_from(MONDAY, bookings=[("thursday", 10, "David Kim")]))
    found = tools["find_booking"].run({"full_name": "David Kim"})
    assert found == {"bookings": [{"id": "2026-12-31T10:00", "label": "Thursday, December 31 at 10 AM"}]}
    cancelled = tools["cancel_booking"].run({"slot": "2026-12-31T10:00", "full_name": "David Kim"})
    assert cancelled == {"status": "cancelled", "slot": "2026-12-31T10:00", "label": "Thursday, December 31 at 10 AM"}
    assert tools["find_booking"].run({"full_name": "David Kim"}) == {"bookings": []}


@pytest.mark.parametrize("slot", ["2026-12-31T11:00", "Thursday at 10 AM"])
def test_cancel_booking_not_found(slot):
    tools = scheduling_tools(SlotCalendar.week_from(MONDAY, bookings=[("thursday", 10, "David Kim")]))
    result = tools["cancel_booking"].run({"slot": slot, "full_name": "David Kim"})
    assert result["status"] == "not_found"
