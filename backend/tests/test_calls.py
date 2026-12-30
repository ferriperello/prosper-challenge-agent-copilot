#
# Tests for an agent's production data: the funnel, flagged issues, the seeded batch of
# generated calls, and the read routes over them.
#

from datetime import datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import create_call_router
from calls import FlaggedIssue, funnel
from runtime import CallRecord
from storage import CallLog, FeedbackStore, UnknownCallError, seed_if_empty
from storage.files import write_json

BACKEND = Path(__file__).parent.parent


def call(nodes: list[str], *tools: tuple[str, dict], target="latest", version=1, ended_by="caller") -> dict:
    """A call record with just what the funnel reads."""
    return {
        "target": target,
        "version": version,
        "ended_by": ended_by,
        "nodes": nodes,
        "tool_calls": [{"tool": tool, "args": {}, "result": result} for tool, result in tools],
    }


BOOKED_NO_CONFIRM = call(
    ["greeting", "collect_details", "offer_times"],
    ("check_availability", {"slots": []}),
    ("book_slot", {"status": "booked"}),
)
CONFIRMED = call(
    ["greeting", "collect_details", "offer_times", "confirm"],
    ("book_slot", {"status": "unavailable"}),
    ("book_slot", {"status": "booked"}),
    ended_by="agent",
)
HUNG_UP_EARLY = call(["greeting"])


# ---- the funnel ----------------------------------------------------------------


def test_the_funnel_counts_nodes_steps_endings_and_tool_answers():
    result = funnel([BOOKED_NO_CONFIRM, CONFIRMED, HUNG_UP_EARLY])

    assert result.calls == 3
    assert result.nodes == {"greeting": 3, "collect_details": 2, "offer_times": 2, "confirm": 1}
    assert result.steps == {
        "greeting → collect_details": 2,
        "collect_details → offer_times": 2,
        "offer_times → confirm": 1,
    }
    assert result.last_nodes == {"offer_times": 1, "confirm": 1, "greeting": 1}
    assert result.ended_by == {"caller": 2, "agent": 1}
    # Tools count every answer; a result with no status is "returned".
    assert result.tools == {
        "check_availability": {"returned": 1},
        "book_slot": {"booked": 2, "unavailable": 1},
    }


def test_a_node_or_step_counts_once_per_call():
    looped = call(["greeting", "collect_details", "greeting", "collect_details"])
    result = funnel([looped])
    assert result.nodes == {"greeting": 1, "collect_details": 1}
    assert result.steps == {"greeting → collect_details": 1, "collect_details → greeting": 1}


def test_the_funnel_counts_production_calls_only():
    test_call = call(["greeting"], target="draft", version=None)
    assert funnel([BOOKED_NO_CONFIRM, test_call]).calls == 1


def test_the_funnel_can_keep_one_version():
    newer = call(["greeting"], version=2)
    assert funnel([BOOKED_NO_CONFIRM, newer], version=2).nodes == {"greeting": 1}
    assert funnel([BOOKED_NO_CONFIRM, newer]).calls == 2


def test_a_record_without_ended_by_counts_as_unknown():
    old = {key: value for key, value in HUNG_UP_EARLY.items() if key != "ended_by"}
    assert funnel([old]).ended_by == {"unknown": 1}


# ---- flagged issues ------------------------------------------------------------


def test_flagged_issues_are_listed_oldest_first_with_their_file_name_as_id(data):
    folder = data / "agents" / "scheduler" / "feedback"
    write_json(folder / "later.json", {"author": "Front desk", "created_at": "2026-12-29T10:00:00+00:00", "text": "b"})
    write_json(folder / "sooner.json", {"author": "Front desk", "created_at": "2026-12-28T10:00:00+00:00", "text": "a"})
    assert [i["id"] for i in FeedbackStore(data).list_feedback("scheduler")] == ["sooner", "later"]


def test_an_agent_with_no_feedback_folder_has_none(data):
    assert FeedbackStore(data).list_feedback("scheduler") == []


# ---- the seeded batch ----------------------------------------------------------


@pytest.fixture
def seeded(tmp_path) -> Path:
    seed_if_empty(tmp_path, BACKEND / "seed")
    return tmp_path


def test_the_seeded_calls_are_generated_production_calls_on_version_1(seeded):
    records = CallLog(seeded).list_calls("scheduler")
    assert len(records) == 12
    for record in records:
        parsed = CallRecord.model_validate(record)
        assert (parsed.source, parsed.target, parsed.version) == ("generated", "latest", 1)
        # Spread over working hours, never at the weekend.
        started = datetime.fromisoformat(parsed.started_at)
        assert 9 <= started.hour < 17
        assert started.weekday() < 5


def test_the_seeded_funnel_shows_calls_that_book_and_never_confirm(seeded):
    result = funnel(CallLog(seeded).list_calls("scheduler"))
    assert result.calls == 12
    booked = result.tools["book_slot"]["booked"]
    # Some calls that booked stopped in offer_times instead of moving on to confirm.
    assert result.last_nodes["offer_times"] > 0
    assert result.nodes.get("confirm", 0) < booked


def test_the_seeded_feedback_points_at_seeded_calls(seeded):
    issues = [FlaggedIssue.model_validate(i) for i in FeedbackStore(seeded).list_feedback("scheduler")]
    assert [i.id for i in issues] == ["no-goodbye-after-booking", "reschedule-double-booked", "ask-date-of-birth"]
    log = CallLog(seeded)
    for issue in issues:
        if issue.call_id:
            assert log.get_call("scheduler", issue.call_id)["id"] == issue.call_id


# ---- routes --------------------------------------------------------------------


@pytest.fixture
def client(seeded) -> TestClient:
    app = FastAPI()
    app.include_router(create_call_router(CallLog(seeded), FeedbackStore(seeded)))
    return TestClient(app)


def test_list_calls_newest_first_without_transcripts(client):
    calls = client.get("/agents/scheduler/calls").json()
    assert len(calls) == 12
    assert calls[0]["started_at"] > calls[-1]["started_at"]
    assert set(calls[0]) == {
        "id", "started_at", "ended_at", "target", "version", "ended_by", "last_node", "turns", "source"
    }


def test_read_one_call(client):
    first = client.get("/agents/scheduler/calls").json()[0]
    record = client.get(f"/agents/scheduler/calls/{first['id']}").json()
    assert record["id"] == first["id"]
    assert record["transcript"][0]["role"] == "assistant"


def test_the_funnel_route_filters_by_version(client):
    assert client.get("/agents/scheduler/funnel").json()["calls"] == 12
    assert client.get("/agents/scheduler/funnel?version=2").json()["calls"] == 0


def test_list_feedback(client):
    issues = client.get("/agents/scheduler/feedback").json()
    assert issues[0]["author"] == "Front desk, Prosper Clinic"


@pytest.mark.parametrize(
    "path",
    [
        "/agents/dermatology-intake/calls",
        "/agents/scheduler/calls/2026-12-01T10-00-00-000000-abcd",
        "/agents/dermatology-intake/funnel",
        "/agents/dermatology-intake/feedback",
    ],
)
def test_unknown_agent_or_call(client, path):
    assert client.get(path).status_code == 404


def test_a_call_id_cannot_leave_the_calls_folder(seeded):
    with pytest.raises(UnknownCallError):
        CallLog(seeded).get_call("scheduler", "..%2Fdraft")
