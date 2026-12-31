#
# Tests for redaction: what the Copilot reads of calls and flagged issues.
#

import json
from pathlib import Path

import pytest

from calls.redact import redact_record, redact_text

CALLS = Path(__file__).parent.parent / "seed" / "agents" / "scheduler" / "calls"
SEEDED = [json.loads(p.read_text()) for p in sorted(CALLS.glob("*.json"))]


def call_of(full_name: str) -> dict:
    """The seeded call in which `full_name` was passed to a function."""
    return next(r for r in SEEDED if full_name in json.dumps(r["tool_calls"]) or full_name in json.dumps(r["transcript"]))


@pytest.mark.parametrize("record", SEEDED, ids=[r["id"] for r in SEEDED])
def test_no_name_passed_to_a_function_survives_anywhere_in_the_record(record):
    names = {
        value
        for entry in [*record["tool_calls"], *(e for e in record["transcript"] if e["role"] == "function_call")]
        for key, value in entry["args"].items()
        if "name" in key
    }
    text = json.dumps(redact_record(record))
    for name in names:
        for word in name.split():
            assert word not in text


def test_the_same_name_gets_the_same_placeholder_everywhere():
    redacted = redact_record(call_of("Sara Kowalski"))
    booking = next(c for c in redacted["tool_calls"] if c["tool"] == "book_slot")
    assert booking["args"]["full_name"] == "[NAME_1]"
    assert any("[NAME_1]" in e.get("text", "") for e in redacted["transcript"] if e["role"] != "function_call")


def test_a_different_name_gets_a_different_placeholder():
    record = {
        "tool_calls": [
            {"tool": "book_slot", "args": {"full_name": "Marta Vidal"}},
            {"tool": "find_booking", "args": {"full_name": "Marta Bidal"}},
        ],
        "transcript": [{"role": "assistant", "text": "Booked for Marta Bidal."}],
    }
    redacted = redact_record(record)
    assert [c["args"]["full_name"] for c in redacted["tool_calls"]] == ["[NAME_1]", "[NAME_2]"]
    # The whole name matches before its words, so the agent's version reads as the second name.
    assert redacted["transcript"][0]["text"] == "Booked for [NAME_2]."


def test_the_stored_record_is_left_alone():
    record = call_of("Sara Kowalski")
    before = json.dumps(record)
    redact_record(record)
    assert json.dumps(record) == before


def test_slot_ids_and_the_record_shape_are_kept():
    redacted = redact_record(call_of("Sara Kowalski"))
    booking = next(c for c in redacted["tool_calls"] if c["tool"] == "book_slot")
    assert booking["args"]["slot"] == booking["result"]["slot"]
    assert booking["args"]["slot"].startswith("20")
    assert redacted.keys() == call_of("Sara Kowalski").keys()


@pytest.mark.parametrize(
    ("said", "heard"),
    [
        ("My number is 655 123 456.", "My number is [PHONE]."),
        ("Call me on +34 655-12-34-56", "Call me on [PHONE]"),
        ("It's ana.torres@example.com", "It's [EMAIL]"),
        ("I was born on June 12th, 1990.", "I was born on [DATE]."),
        ("Date of birth 12/06/1990", "Date of birth [DATE]"),
        ("Born 12 of June 1990", "Born [DATE]"),
        ("1990-06-12", "[DATE]"),
    ],
)
def test_free_text_patterns(said, heard):
    assert redact_text(said) == heard


@pytest.mark.parametrize(
    "said",
    ["Thursday at 10 AM works.", "I have two options: 9 AM or 2 PM.", "December 28 at 3 PM."],
)
def test_appointment_times_are_kept(said):
    assert redact_text(said) == said


def test_what_redaction_misses_is_documented_by_a_test():
    # Spelled-out dates pass through: speech-to-text often writes them this way.
    assert redact_text("June twelfth, nineteen ninety") == "June twelfth, nineteen ninety"
