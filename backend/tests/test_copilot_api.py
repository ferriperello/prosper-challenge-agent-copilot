#
# Tests for the Copilot's routes, with a scripted model.
#

import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.copilot_routes import create_copilot_router
from copilot import CopilotService, RoundFeed
from storage import ConversationStore
from copilot_script import call, message, scripted
from test_copilot_round import FIX


def app_with(root, deps, client) -> TestClient:
    app = FastAPI()
    app.include_router(create_copilot_router(CopilotService(deps, ConversationStore(root), RoundFeed(), client, "gpt-5.5")))
    return TestClient(app)


def settled(api: TestClient) -> dict:
    """Reads the conversation until its round is done."""
    for _ in range(200):
        conversation = api.get("/agents/scheduler/copilot").json()
        if conversation["status"] != "running":
            return conversation
        time.sleep(0.01)
    raise AssertionError("the round never finished")


@pytest.fixture
def api(root, deps):
    client = scripted(
        [call("edit_text", FIX, "c1")],
        [call("propose", {"summary": "Moves on to confirm.", "addresses": ["no-goodbye-after-booking"]}, "c2")],
        [message("Ready for review.")],
    )
    # `with` keeps the test client's event loop alive between requests, for the background round.
    with app_with(root, deps, client) as api:
        yield api


def test_the_first_read_starts_an_empty_conversation(api):
    conversation = api.get("/agents/scheduler/copilot").json()
    assert (conversation["turns"], conversation["proposal"], conversation["status"]) == ([], None, "idle")
    assert "items" not in conversation


def test_a_message_starts_a_round_that_ends_with_a_proposal(api):
    response = api.post("/agents/scheduler/copilot/messages", json={"text": "What's wrong with the calls?"})
    assert response.status_code == 202
    assert response.json()["status"] == "running"

    conversation = settled(api)
    assert conversation["turns"][-1]["text"] == "Ready for review."
    proposal = conversation["proposal"]
    assert proposal["summary"] == "Moves on to confirm."
    assert [(n["node"], n["change"]) for n in proposal["diff"]["nodes"]] == [("offer_times", "changed")]
    assert [i for i in proposal["issues"] if i["severity"] == "error"] == []


def test_the_events_replay_the_round_after_the_last_id(api):
    api.post("/agents/scheduler/copilot/messages", json={"text": "Fix it."})
    settled(api)
    stream = api.get("/agents/scheduler/copilot/events").text
    blocks = [b for b in stream.split("\n\n") if b]
    assert blocks[0].startswith("id: 1\nevent: tool_call\ndata: ")
    assert json.loads(blocks[0].split("data: ", 1)[1])["tool"] == "edit_text"
    assert blocks[-1].split("\n")[1] == "event: round_done"

    resumed = api.get("/agents/scheduler/copilot/events", headers={"Last-Event-ID": "3"}).text
    assert resumed.startswith("id: 4\n")


def test_accept_then_nothing_left_to_accept(api):
    api.post("/agents/scheduler/copilot/messages", json={"text": "Fix it."})
    settled(api)
    assert api.post("/agents/scheduler/copilot/accept").json()["proposal"] is None
    assert api.post("/agents/scheduler/copilot/accept").status_code == 404


def test_accept_refuses_a_changed_draft(api, deps):
    api.post("/agents/scheduler/copilot/messages", json={"text": "Fix it."})
    settled(api)
    deps.agents.save_draft("scheduler", {**deps.agents.get_draft("scheduler"), "persona": "You are brief."})
    assert api.post("/agents/scheduler/copilot/accept").status_code == 409


def test_discard_and_new_conversation(api):
    api.post("/agents/scheduler/copilot/messages", json={"text": "Fix it."})
    first = settled(api)
    assert api.post("/agents/scheduler/copilot/discard").json()["proposal"] is None
    new = api.post("/agents/scheduler/copilot/new").json()
    assert new["id"] != first["id"] and new["turns"] == []


def test_an_unknown_agent_is_404(api):
    assert api.get("/agents/billing/copilot").status_code == 404


def test_the_proposal_carries_the_cards_it_moved(api, root):
    api.post("/agents/scheduler/copilot/messages", json={"text": "Fix it."})
    stored = settled(api)
    store = ConversationStore(root)
    conversation = store.current("scheduler")
    conversation["proposal"]["layout"] = {"greeting": {"x": 0, "y": 176}}
    store.save("scheduler", conversation)

    assert stored["proposal"]["layout"] == {}
    assert api.get("/agents/scheduler/copilot").json()["proposal"]["layout"] == {"greeting": {"x": 0, "y": 176}}
