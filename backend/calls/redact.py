#
# Redaction: copies of call records and flagged issues with personal data hidden,
# for the Copilot to read. Stored records keep everything; only what's sent to the
# Copilot's model is redacted.
#
# Two layers:
# - Names the record itself gives away: every function argument whose key holds
#   "name" (`full_name` in `book_slot`, `find_booking`, `cancel_booking`, and in an
#   edge such as `record_details`). Each name, and each of its words, is replaced
#   throughout the record by a placeholder numbered per record, `[NAME_1]`, so a name
#   the agent got wrong stays visibly different from the one the caller gave.
# - Patterns in free text: phone numbers, emails, and dates written with a year,
#   which look like dates of birth. Only in what the caller and agent say and in
#   flagged issues: slot ids in tool calls are dates too, and the Copilot needs them.
#
# It misses what speech-to-text writes out in words ("June twelfth, nineteen
# ninety"), a name said but never passed to a function, and health details.
#

import copy
import re
from typing import Any

PHONE = "[PHONE]"
EMAIL = "[EMAIL]"
DATE = "[DATE]"

# `re.compile` builds a pattern once; `\b` is a word boundary, `\d` a digit.
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
# Seven or more digits, maybe grouped by spaces, dots or dashes, maybe after a "+".
_PHONE = re.compile(r"(?<!\w)\+?\d(?:[\s.-]?\d){6,}(?!\w)")
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_YEAR = r"(?:19|20)\d{2}"
# A date with a year: "12/06/1990", "1990-06-12", "June 12th, 1990", "12 June 1990".
# An appointment rarely says its year, so these are most likely dates of birth.
_DATE = re.compile(
    rf"\b(?:\d{{1,2}}[/.-]\d{{1,2}}[/.-]{_YEAR}|{_YEAR}-\d{{1,2}}-\d{{1,2}}"
    rf"|{_MONTH}\.?\s+{_DAY},?\s+{_YEAR}|{_DAY}(?:\s+of)?\s+{_MONTH}\.?,?\s+{_YEAR})\b",
    re.IGNORECASE,
)


def redact_text(text: str) -> str:
    """Hide emails, phone numbers and dates with a year in free text."""
    # Dates first, so "12-06-1990" isn't read as a phone number.
    text = _DATE.sub(DATE, text)
    text = _EMAIL.sub(EMAIL, text)
    return _PHONE.sub(PHONE, text)


def redact_record(record: dict) -> dict:
    """A copy of a call record with its callers' names and free-text personal data hidden."""
    names = _names_in(record)
    redacted = _replace_names(copy.deepcopy(record), names)
    for entry in redacted.get("transcript", []):
        if entry.get("role") in ("user", "assistant") and isinstance(entry.get("text"), str):
            entry["text"] = redact_text(entry["text"])
    return redacted


def _names_in(record: dict) -> list[str]:
    """Every distinct name passed to a function in the record, in the order they appear."""
    calls = [*record.get("tool_calls", []), *(e for e in record.get("transcript", []) if e.get("role") == "function_call")]
    names: list[str] = []
    for call in calls:
        for key, value in (call.get("args") or {}).items():
            if "name" in key.lower() and isinstance(value, str) and value.strip() and value.strip() not in names:
                names.append(value.strip())
    return names


def _replace_names(value: Any, names: list[str]) -> Any:
    """`value` with each name, and each word of it, replaced by its placeholder, at any depth."""
    if not names:
        return value
    # Whole names before their words, longest first, so "Sara Kowalski" becomes one
    # placeholder, not two.
    words: dict[str, str] = {}
    for number, name in enumerate(names, start=1):
        placeholder = f"[NAME_{number}]"
        words.setdefault(name.lower(), placeholder)
        for word in name.split():
            # Words of two letters or fewer ("Al", "Li") would match too much ordinary text.
            if len(word) > 2:
                words.setdefault(word.lower(), placeholder)
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")\b",
        re.IGNORECASE,
    )

    def walk(item: Any) -> Any:
        if isinstance(item, str):
            return pattern.sub(lambda match: words[match.group(0).lower()], item)
        if isinstance(item, list):
            return [walk(i) for i in item]
        if isinstance(item, dict):
            return {k: walk(v) for k, v in item.items()}
        return item

    return walk(value)
