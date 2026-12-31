#
# Tests for the Copilot's live feed and its conversation storage.
#

import asyncio

import pytest

from copilot.events import RoundFeed
from storage import AgentStore, ConversationStore, FeedbackStore, ScenarioStore, UnknownIssueError


async def collect(feed: RoundFeed, agent_id: str, after: int | None = None) -> list[tuple[int, str]]:
    return [(e.id, e.type) async for e in feed.follow(agent_id, after)]


def test_a_follower_gets_every_event_then_stops_at_the_end():
    async def run():
        feed = RoundFeed()
        feed.start("scheduler")
        follower = asyncio.create_task(collect(feed, "scheduler"))
        await feed.publish("scheduler", "text", {"delta": "Looking"})
        await feed.publish("scheduler", "tool_call", {"tool": "call_stats"})
        await feed.publish("scheduler", "round_done")
        assert await follower == [(1, "text"), (2, "tool_call"), (3, "round_done")]

    asyncio.run(run())


def test_a_reconnect_resumes_after_its_last_event():
    async def run():
        feed = RoundFeed()
        feed.start("scheduler")
        for _ in range(3):
            await feed.publish("scheduler", "text", {"delta": "."})
        await feed.publish("scheduler", "round_done")
        assert await collect(feed, "scheduler", after=2) == [(3, "text"), (4, "round_done")]

    asyncio.run(run())


def test_a_new_round_keeps_counting_and_drops_the_old_events():
    async def run():
        feed = RoundFeed()
        feed.start("scheduler")
        await feed.publish("scheduler", "round_done")
        feed.start("scheduler")
        await feed.publish("scheduler", "error", {"message": "OpenAI is down"})
        assert await collect(feed, "scheduler") == [(2, "error")]

    asyncio.run(run())


def test_no_round_in_memory_yields_nothing():
    async def run():
        assert await collect(RoundFeed(), "scheduler") == []

    asyncio.run(run())


@pytest.fixture
def root(tmp_path):
    AgentStore(tmp_path).create_agent("Scheduler", {"name": "Scheduler"})
    return tmp_path


def test_the_newest_conversation_is_current_and_old_ones_stay(root):
    store = ConversationStore(root)
    assert store.current("scheduler") is None
    first = store.start_new("scheduler")
    second = store.start_new("scheduler")
    assert store.current("scheduler")["id"] == second["id"]
    assert len(list((root / "agents" / "scheduler" / "conversations").glob("*.json"))) == 2
    assert first["id"] < second["id"]


def test_a_saved_scenario_gets_an_id_from_its_name(root):
    store = ScenarioStore(root)
    scenario = {"id": "draft-id", "name": "Caller who wants to move an appointment", "goal": "Move it."}
    first = store.save_scenario("scheduler", scenario)
    second = store.save_scenario("scheduler", scenario)
    assert (first, second) == ("caller-who-wants-to-move-an-appointment", "caller-who-wants-to-move-an-appointment-2")
    assert store.list_scenarios("scheduler")[0]["goal"] == "Move it."


def test_an_issue_is_marked_addressed(root):
    folder = root / "agents" / "scheduler" / "feedback"
    folder.mkdir()
    (folder / "no-goodbye.json").write_text('{"author": "Front desk", "created_at": "2026-12-29T10:00:00Z", "text": "No goodbye."}')
    store = FeedbackStore(root)
    store.mark_addressed("scheduler", "no-goodbye", {"at": "2026-12-31T10:00:00Z", "conversation": "c1", "summary": "Moves on."})
    assert store.list_feedback("scheduler")[0]["addressed"]["conversation"] == "c1"
    with pytest.raises(UnknownIssueError):
        store.mark_addressed("scheduler", "../draft", {})
