#
# Tests for the editor API. Each test runs the routes on a fresh FastAPI app
# over its own data folder (the `data` fixture in conftest.py), through FastAPI's TestClient, which sends
# requests to the app in memory without starting a server.
#

import copy
import json

from datetime import date
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import create_router
from storage import AgentStore
from tools.scheduling import SlotCalendar, scheduling_tools

TOOLS = scheduling_tools(SlotCalendar.week_from(date(2026, 12, 28)))


@pytest.fixture
def client(data) -> TestClient:
    app = FastAPI()
    app.include_router(create_router(AgentStore(data), TOOLS))
    return TestClient(app)


def stored_draft(data: Path, agent_id: str = "scheduler") -> dict:
    return json.loads((data / "agents" / agent_id / "draft.json").read_text())


# ---- agents -----------------------------------------------------------------


def test_list_agents(client):
    assert client.get("/agents").json() == [{"id": "scheduler", "name": "Prosper Scheduler"}]


def test_create_agent_starts_valid_and_callable(client):
    created = client.post("/agents", json={"name": "Front Desk"})
    assert created.status_code == 201
    assert created.json() == {"id": "front-desk", "name": "Front Desk"}
    agent = client.get("/agents/front-desk").json()
    assert agent["graph"]["initial_node"] == "greeting"
    # The voice and model the seeded agents use, shown in the editor from the start.
    assert (agent["graph"]["voice_id"], agent["graph"]["model"]) == ("21m00Tcm4TlvDq8ikWAM", "gpt-4o")
    assert agent["issues"] == []


def test_get_agent(client, data):
    agent = client.get("/agents/scheduler").json()
    assert agent["versions"] == [1]
    assert agent["layout"] == {}
    assert agent["issues"] == []
    assert agent["graph"] == stored_draft(data)


def test_unknown_agent_is_404(client):
    assert client.get("/agents/dermatology-intake").status_code == 404
    assert client.put("/agents/dermatology-intake/draft", json={}).status_code == 404
    assert client.post("/agents/dermatology-intake/versions").status_code == 404


def test_an_id_outside_the_safe_characters_is_404(client):
    assert client.get("/agents/Scheduler").status_code == 404


# ---- draft ------------------------------------------------------------------


def test_save_layout_only_leaves_the_graph_alone(client, data):
    before = stored_draft(data)
    response = client.put("/agents/scheduler/draft", json={"layout": {"greeting": {"x": 0, "y": 0}}})
    assert response.json() == {"issues": []}
    assert stored_draft(data) == before
    assert client.get("/agents/scheduler").json()["layout"] == {"greeting": {"x": 0.0, "y": 0.0}}


def test_save_graph_only_leaves_the_layout_alone(client, data):
    client.put("/agents/scheduler/draft", json={"layout": {"greeting": {"x": 10, "y": 20}}})
    graph = stored_draft(data)
    graph["persona"] = "You are a brisk receptionist."
    client.put("/agents/scheduler/draft", json={"graph": graph})
    assert stored_draft(data)["persona"] == "You are a brisk receptionist."
    assert client.get("/agents/scheduler").json()["layout"] == {"greeting": {"x": 10.0, "y": 20.0}}


def test_an_incomplete_draft_is_stored_and_its_issues_returned(client, data):
    graph = stored_draft(data)
    graph["nodes"][0]["edges"][0]["target"] = ""
    response = client.put("/agents/scheduler/draft", json={"graph": graph})
    assert response.json() == {
        "issues": [
            {
                "severity": "error",
                "message": "'choose_intent' in 'greeting' has no 'target'.",
                "node": "greeting",
                "function": "choose_intent",
            }
        ]
    }
    assert stored_draft(data)["nodes"][0]["edges"][0]["target"] == ""


def test_the_stored_draft_is_exactly_what_was_sent(client, data):
    graph = stored_draft(data)
    graph["nodes"][0]["ui_note"] = "kept, though no model names it"
    client.put("/agents/scheduler/draft", json={"graph": graph})
    assert stored_draft(data) == graph


def test_saving_the_graph_as_opened_keeps_every_field(client, data):
    # What autosave does: the editor opens the agent and sends its graph back. The
    # agent-level fields must survive, even though the file's key order may change.
    before = stored_draft(data)
    graph = client.get("/agents/scheduler").json()["graph"]
    client.put("/agents/scheduler/draft", json={"graph": graph})
    after = stored_draft(data)
    assert after == before
    assert {"persona", "voice_id", "model"} <= after.keys()


def test_nulls_are_not_stored(client, data):
    graph = stored_draft(data)
    graph["nodes"][0]["role_message"] = None
    client.put("/agents/scheduler/draft", json={"graph": graph})
    assert "role_message" not in stored_draft(data)["nodes"][0]


def test_a_wrong_type_is_refused_before_validation(client):
    graph = {"name": "Prosper Scheduler", "nodes": [{"name": "greeting", "edges": [{"required": "slot"}]}]}
    assert client.put("/agents/scheduler/draft", json={"graph": graph}).status_code == 422


# ---- versions ---------------------------------------------------------------


def test_save_a_version(client):
    response = client.post("/agents/scheduler/versions")
    assert response.status_code == 201
    assert response.json() == {"version": 2}
    assert client.get("/agents/scheduler").json()["versions"] == [1, 2]


def test_save_is_refused_with_the_issues_when_the_draft_has_errors(client, data):
    graph = stored_draft(data)
    graph["initial_node"] = "welcome"
    client.put("/agents/scheduler/draft", json={"graph": graph})
    response = client.post("/agents/scheduler/versions")
    assert response.status_code == 422
    assert response.json()["issues"][0]["message"] == "The start node 'welcome' does not exist."
    assert client.get("/agents/scheduler").json()["versions"] == [1]


# ---- validate and tools -----------------------------------------------------


def test_validate_returns_issues_and_stores_nothing(client, data):
    before = stored_draft(data)
    graph = copy.deepcopy(before)
    graph["nodes"][2]["tools"].append("cancel_appointment")
    response = client.post("/agents/validate", json={"graph": graph})
    assert response.json()["issues"][0]["function"] == "cancel_appointment"
    assert stored_draft(data) == before


def test_list_tools(client):
    tools = client.get("/tools").json()
    assert [t["name"] for t in tools] == ["check_availability", "book_slot", "find_booking", "cancel_booking"]
    assert tools[1]["required"] == ["slot", "full_name"]


def test_operations_are_named_after_their_functions(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert paths["/agents"]["get"]["operationId"] == "list_agents"
    assert paths["/agents/{agent_id}/draft"]["put"]["operationId"] == "save_draft"
