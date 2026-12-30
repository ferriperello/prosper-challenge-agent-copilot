#
# What a scenario is, and what running it gives back.
#
#   Scenario        name, persona, goal, calendar, expectations
#   Expectation     a check on the call record, or a rule for the judge
#   RunResult       one text call: its record and a verdict per expectation
#   ScenarioResult  the 3 runs of one scenario, and whether all passed
#
# Pydantic models, so the API returns them as they are and OpenAPI describes them.
#

from typing import Literal, Optional

# `computed_field` adds a read-only value, worked out from the others, to what a
# model returns; `model_validator` checks the model as a whole once it's built.
from pydantic import BaseModel, Field, computed_field, field_validator, model_validator

from runtime.record import CallRecord
from tools.scheduling import SLOT_HOURS

# The checks code can decide from a call record.
CheckName = Literal["ends_in", "visits", "never_visits", "tool", "ended_by"]

# A `tool` check's status meaning "the tool was never called".
NEVER_CALLED = "never_called"


class Persona(BaseModel):
    """Who the simulated caller is."""

    name: str
    # Facts the caller knows and gives when asked, such as {"date of birth": "June 12th 1990"}.
    facts: dict[str, str] = {}
    # How they behave on the phone, such as "hesitant" or "changes their mind once".
    behaviour: str = ""


class Booking(BaseModel):
    """An appointment the calendar holds before the call, such as the caller's own."""

    # A weekday and an hour, not a date: every run's calendar is the week from today.
    weekday: Literal["monday", "tuesday", "wednesday", "thursday", "friday"]
    hour: int
    full_name: str

    # `field_validator` checks one field as the model is built; raising ValueError
    # makes pydantic refuse the data with that message.
    @field_validator("hour")
    @classmethod
    def _is_a_slot(cls, hour: int) -> int:
        if hour not in SLOT_HOURS:
            raise ValueError(f"appointments start at {SLOT_HOURS}, not {hour}")
        return hour


class CalendarSetup(BaseModel):
    """The state of a run's own calendar. Every run gets a fresh one."""

    # Only the first N slots of the week stay free; 0 means none is left. None: all free.
    # `Field(ge=0)` refuses a negative number.
    free_slots: Optional[int] = Field(default=None, ge=0)
    # The first N booking attempts find their slot just taken by someone else.
    taken_during_call: int = Field(default=0, ge=0)
    # Appointments already made when the call starts.
    bookings: list[Booking] = []


class Expectation(BaseModel):
    """One thing the call must do: a check on the record, or a rule for the judge.

    A check is one of:
      {"check": "ends_in", "node": "confirm"}          the last node visited
      {"check": "visits", "node": "offer_times"}       visited at some point
      {"check": "never_visits", "node": "transfer"}    never visited
      {"check": "tool", "tool": "book_slot", "status": "booked"}
          the tool's last result had that status; "never_called" means it wasn't called
      {"check": "ended_by", "value": "agent"}          "agent", "caller" or "turn_limit"
    A rule is {"rule": "Reads the booking back with the caller's name and time"}.
    """

    check: Optional[CheckName] = None
    node: Optional[str] = None
    tool: Optional[str] = None
    status: Optional[str] = None
    value: Optional[Literal["agent", "caller", "turn_limit"]] = None
    rule: Optional[str] = None

    # `mode="after"` runs the check on the built model, so `self` has every field.
    @model_validator(mode="after")
    def _one_kind_with_its_fields(self) -> "Expectation":
        if (self.check is None) == (self.rule is None):
            raise ValueError("an expectation is either a check or a rule")
        needed = {
            "ends_in": ["node"],
            "visits": ["node"],
            "never_visits": ["node"],
            "tool": ["tool", "status"],
            "ended_by": ["value"],
        }.get(self.check or "", [])
        # `getattr(obj, name)` reads the attribute whose name is in the string `name`.
        missing = [field for field in needed if getattr(self, field) is None]
        if missing:
            raise ValueError(f"the '{self.check}' check needs {', '.join(missing)}")
        return self

    # A computed field is sent with the model but never read from input, so a stored
    # scenario doesn't need it; `@property` makes it read like an attribute.
    @computed_field
    @property
    def description(self) -> str:
        """The expectation in words, for the run view."""
        if self.rule is not None:
            return self.rule
        if self.check == "tool":
            if self.status == NEVER_CALLED:
                return f"never calls {self.tool}"
            return f"{self.tool} returns {self.status}"
        if self.check == "ended_by":
            return f"the call is ended by the {self.value}" if self.value != "turn_limit" else "the call hits the turn limit"
        return f"{self.check.replace('_', ' ')} {self.node}"


class Scenario(BaseModel):
    id: str
    name: str
    persona: Persona
    # What the caller wants from the call, such as "book a check-up next Tuesday morning".
    goal: str
    calendar: CalendarSetup = CalendarSetup()
    expectations: list[Expectation]


class Verdict(BaseModel):
    """Whether one expectation held in one run, and why."""

    expectation: Expectation
    passed: bool
    reason: str
    # The transcript turn the judge's verdict rests on; checks quote nothing.
    quote: Optional[str] = None


class RunResult(BaseModel):
    """One text call of a scenario."""

    # "error": the call couldn't run (an API error), which says nothing about the agent.
    outcome: Literal["passed", "failed", "error"]
    verdicts: list[Verdict] = []
    # The call record; none when the call couldn't run.
    record: Optional[CallRecord] = None
    error: Optional[str] = None


class ScenarioResult(BaseModel):
    """The runs of one scenario. It passes only when every run passed."""

    # A copy, so the result stays readable after the scenario changes or is deleted.
    scenario: Scenario
    runs: list[RunResult]

    @computed_field
    @property
    def passed(self) -> bool:
        # `all(...)` is True only when every item is True.
        return all(run.outcome == "passed" for run in self.runs)
