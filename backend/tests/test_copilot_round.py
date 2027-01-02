#
# Tests for the Copilot's rounds: its tools, the loop on a scripted model, and the
# proposal's lifecycle. `root` and `deps` come from conftest.py; the scripted model
# from copilot_script.py.
#

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from copilot import loop
from copilot.conversation import Conversation
from copilot.events import RoundFeed
from copilot.service import CopilotService, DraftChanged, IssueGone, NoProposal, ProposalHasErrors, RoundRunning
from copilot.tools import CopilotTools
from copilot_script import call, message, scripted, thought
from storage import ConversationStore

BOOK_SENTENCE = "When they choose one, book it with book_slot, using the slot's id and the caller's full name."
MOVE_ON = " After book_slot confirms the booking, call select_time with the booked slot to move on."
SARAS_CALL = "2026-12-29T09-00-54-000000-3825"
FIX = {"node": "offer_times", "old": BOOK_SENTENCE, "new": BOOK_SENTENCE + MOVE_ON}
RESCHEDULE = {
    "name": "Caller who wants to move an appointment",
    "persona": {"name": "Nadia Rahman"},
    "goal": "Move her Wednesday 3 PM appointment to Friday.",
    "calendar": {"bookings": [{"weekday": "wednesday", "hour": 15, "full_name": "Nadia Rahman"}]},
    "expectations": [{"check": "tool", "tool": "cancel_booking", "status": "cancelled"}],
}


def service(root, deps, client) -> CopilotService:
    return CopilotService(deps, ConversationStore(root), RoundFeed(), client, "gpt-5.5")


def run_round(copilot: CopilotService, text: str) -> list[tuple[str, dict]]:
    """Send a message, wait for the round, and return its events."""

    async def go():
        await copilot.send("scheduler", text)
        await copilot.wait("scheduler")
        return [(e.type, e.data) async for e in copilot.feed.follow("scheduler")]

    return asyncio.run(go())


def prompt_of(graph: dict, node: str) -> str:
    return next(n for n in graph["nodes"] if n["name"] == node)["task_messages"][0]["content"]


# ---- a whole round ------------------------------------------------------------------


def test_a_round_fixes_offer_times_and_proposes(root, deps):
    client = scripted(
        [thought(), call("edit_text", FIX, "c1")],
        [call("run_scenarios", {}, "c2")],
        [call("propose", {"summary": "Moves on to confirm.", "addresses": ["no-goodbye-after-booking"]}, "c3")],
        [message("The proposal is ready.")],
    )
    copilot = service(root, deps, client)
    events = run_round(copilot, "What's wrong with the calls?")

    conversation = copilot.current("scheduler")
    assert conversation.status == "idle"
    assert prompt_of(conversation.proposal.graph.model_dump(), "offer_times").endswith(
        BOOK_SENTENCE + MOVE_ON + " If the slot is no longer free, apologise and offer two other free slots."
    )
    # The draft is untouched until you accept.
    assert MOVE_ON not in prompt_of(deps.agents.get_draft("scheduler"), "offer_times")
    assert [t.role for t in conversation.turns] == ["user", "assistant"]
    assert conversation.turns[1].text == "The proposal is ready."
    assert [s.tool for s in conversation.turns[1].steps] == ["edit_text", "run_scenarios", "propose"]
    assert conversation.proposal.addresses == ["no-goodbye-after-booking"]

    types = [t for t, _ in events]
    assert types[0] == "tool_call" and types[-1] == "round_done"
    assert {"edit", "scenario_progress", "proposal_ready", "text"} <= set(types)
    edit = next(data for t, data in events if t == "edit")
    assert edit["diff"]["nodes"][0]["node"] == "offer_times"


def test_every_step_sends_back_the_models_items_without_storing_at_openai(root, deps):
    client = scripted([thought(), call("get_graph", {}, "c1")], [message("Four nodes.")])
    run_round(service(root, deps, client), "How many nodes?")

    second = client.responses.create.call_args_list[1].kwargs
    assert second["store"] is False
    assert second["include"] == ["reasoning.encrypted_content"]
    assert [i.get("type", i.get("role")) for i in second["input"]] == ["user", "reasoning", "function_call", "function_call_output"]
    assert second["input"][1]["encrypted_content"] == "opaque"


def test_a_tool_mistake_goes_back_to_the_model(root, deps):
    client = scripted([call("remove_node", {"node": "billing"}, "c1")], [message("There is no billing node.")])
    copilot = service(root, deps, client)
    run_round(copilot, "Remove billing.")

    output = client.responses.create.call_args_list[1].kwargs["input"][-1]
    assert "no node named 'billing'" in json.loads(output["output"])["error"]
    assert copilot.current("scheduler").turns[1].steps[0].error.startswith("There is no node")


def test_the_step_limit_asks_for_a_summary_without_tools(root, deps, monkeypatch):
    monkeypatch.setattr(loop, "MAX_STEPS", 2)
    client = scripted(
        [call("get_graph", {}, "c1")],
        [call("get_graph", {}, "c2")],
        [message("I stopped after reading the graph twice.")],
    )
    copilot = service(root, deps, client)
    run_round(copilot, "Look around.")

    last = client.responses.create.call_args_list[2].kwargs
    assert last["tool_choice"] == "none"
    assert last["input"][-1]["role"] == "developer"
    assert copilot.current("scheduler").turns[1].text == "I stopped after reading the graph twice."


def test_a_failed_model_request_ends_the_round_with_an_error(root, deps):
    client = MagicMock()
    client.responses.create = AsyncMock(side_effect=RuntimeError("OpenAI is down"))
    copilot = service(root, deps, client)
    events = run_round(copilot, "Hello?")

    assert events[-1] == ("error", {"message": "OpenAI is down"})
    conversation = copilot.current("scheduler")
    assert conversation.status == "error"
    assert "OpenAI is down" in conversation.turns[-1].text


# ---- the proposal's lifecycle -----------------------------------------------------


def proposed(root, deps) -> CopilotService:
    client = scripted(
        [call("write_scenario", RESCHEDULE, "c1"), call("edit_text", FIX, "c2")],
        [call("propose", {"summary": "Moves on to confirm.", "addresses": ["no-goodbye-after-booking"]}, "c3")],
        [message("Ready.")],
    )
    copilot = service(root, deps, client)
    run_round(copilot, "Fix the calls.")
    return copilot


def test_accept_puts_the_proposal_in_the_draft_with_its_scenarios_and_marks_the_issues(root, deps):
    copilot = proposed(root, deps)
    conversation = copilot.accept("scheduler")

    assert conversation.proposal is None
    assert MOVE_ON in prompt_of(deps.agents.get_draft("scheduler"), "offer_times")
    assert "caller-who-wants-to-move-an-appointment" in [s["id"] for s in deps.scenarios.list_scenarios("scheduler")]
    issue = next(i for i in deps.feedback.list_feedback("scheduler") if i["id"] == "no-goodbye-after-booking")
    assert issue["addressed"]["summary"] == "Moves on to confirm."
    assert issue["addressed"]["conversation"] == conversation.id


def test_accept_saves_the_cards_it_moved_and_keeps_the_other_positions(root, deps):
    deps.agents.save_layout("scheduler", {"greeting": {"x": 0, "y": 0}, "confirm": {"x": 900, "y": 40}})
    copilot = proposed(root, deps)
    conversation = copilot.current("scheduler")
    conversation.proposal.layout = {"greeting": {"x": 0, "y": 176}}
    ConversationStore(root).save("scheduler", conversation.model_dump(mode="json"))

    copilot.accept("scheduler")

    assert deps.agents.get_layout("scheduler") == {"greeting": {"x": 0, "y": 176}, "confirm": {"x": 900, "y": 40}}


def test_accept_refuses_when_the_draft_changed_since_the_proposal(root, deps):
    copilot = proposed(root, deps)
    draft = deps.agents.get_draft("scheduler")
    deps.agents.save_draft("scheduler", {**draft, "persona": "You are brief."})
    with pytest.raises(DraftChanged):
        copilot.accept("scheduler")


def test_discard_drops_the_proposal_and_leaves_the_draft(root, deps):
    copilot = proposed(root, deps)
    before = deps.agents.get_draft("scheduler")
    assert copilot.discard("scheduler").proposal is None
    assert deps.agents.get_draft("scheduler") == before
    with pytest.raises(NoProposal):
        copilot.discard("scheduler")


def test_a_new_conversation_keeps_the_old_one(root, deps):
    copilot = proposed(root, deps)
    old = copilot.current("scheduler")
    new = copilot.start_new("scheduler")
    assert (new.turns, new.proposal) == ([], None)
    assert copilot.current("scheduler").id == new.id != old.id


def test_nothing_else_runs_while_a_round_runs(root, deps):
    copilot = service(root, deps, scripted([message("Hi.")]))

    async def go():
        await copilot.send("scheduler", "Hello")
        with pytest.raises(RoundRunning):
            await copilot.send("scheduler", "Again")
        with pytest.raises(RoundRunning):
            copilot.start_new("scheduler")
        await copilot.wait("scheduler")

    asyncio.run(go())


def test_accept_refuses_a_proposal_with_errors(root, deps):
    copilot = proposed(root, deps)
    conversation = copilot.current("scheduler")
    graph = conversation.proposal.graph
    conversation.proposal.graph = graph.model_copy(update={"nodes": [n for n in graph.nodes if n.name != "confirm"]})
    ConversationStore(root).save("scheduler", conversation.model_dump(mode="json"))
    before = deps.agents.get_draft("scheduler")

    with pytest.raises(ProposalHasErrors):
        copilot.accept("scheduler")
    assert deps.agents.get_draft("scheduler") == before


def test_accept_writes_nothing_when_an_issue_it_addresses_is_gone(root, deps):
    copilot = proposed(root, deps)
    conversation = copilot.current("scheduler")
    conversation.proposal.addresses = ["no-goodbye-after-booking", "deleted-since"]
    ConversationStore(root).save("scheduler", conversation.model_dump(mode="json"))
    before = deps.agents.get_draft("scheduler")

    with pytest.raises(IssueGone):
        copilot.accept("scheduler")
    assert deps.agents.get_draft("scheduler") == before
    assert "caller-who-wants-to-move-an-appointment" not in [s["id"] for s in deps.scenarios.list_scenarios("scheduler")]
    issue = next(i for i in deps.feedback.list_feedback("scheduler") if i["id"] == "no-goodbye-after-booking")
    assert "addressed" not in issue


def test_a_round_answers_a_tool_call_an_earlier_round_left_open(root, deps):
    client = scripted([message("Hi.")])
    copilot = service(root, deps, client)
    conversation = copilot.current("scheduler")
    conversation.items = [{"type": "function_call", "call_id": "c9", "name": "call_stats", "arguments": "{}"}]
    ConversationStore(root).save("scheduler", conversation.model_dump(mode="json"))

    run_round(copilot, "Hello again")

    sent = client.responses.create.call_args.kwargs["input"]
    output = next(i for i in sent if i.get("type") == "function_call_output")
    assert output["call_id"] == "c9" and "stopped" in output["output"]
    assert sent[-1] == {"role": "user", "content": "Hello again"}


def test_a_round_trims_the_long_results_of_earlier_rounds(root, deps):
    client = scripted([message("Hi.")])
    copilot = service(root, deps, client)
    conversation = copilot.current("scheduler")
    graph = json.dumps({"graph": deps.agents.get_draft("scheduler")})
    conversation.items = [
        {"type": "function_call", "call_id": "c1", "name": "get_graph", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c1", "output": graph},
        {"type": "function_call", "call_id": "c2", "name": "call_stats", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c2", "output": '{"calls": 12}'},
    ]
    ConversationStore(root).save("scheduler", conversation.model_dump(mode="json"))
    assert len(graph) > loop.MAX_EARLIER_OUTPUT

    run_round(copilot, "Hello again")

    sent = client.responses.create.call_args.kwargs["input"]
    outputs = {i["call_id"]: i["output"] for i in sent if i.get("type") == "function_call_output"}
    assert outputs == {"c1": loop.TRIMMED_OUTPUT, "c2": '{"calls": 12}'}


def test_a_round_stopped_by_a_restart_reads_as_failed(root, deps):
    copilot = service(root, deps, scripted())
    conversation = copilot.current("scheduler")
    ConversationStore(root).save("scheduler", {**conversation.model_dump(mode="json"), "status": "running"})
    assert service(root, deps, scripted()).current("scheduler").status == "error"


# ---- tools on their own -----------------------------------------------------------


def tools_for(deps) -> CopilotTools:
    conversation = Conversation(id="c", agent_id="scheduler", started_at="2026-12-31T10:00:00Z")
    return CopilotTools("scheduler", conversation, deps, AsyncMock())


def test_read_call_is_redacted(deps):
    record = asyncio.run(tools_for(deps).call("read_call", {"call_id": SARAS_CALL}))
    assert "Sara" not in json.dumps(record) and "Kowalski" not in json.dumps(record)
    assert "[NAME_1]" in json.dumps(record["transcript"])


def test_call_stats_is_the_funnel(deps):
    stats = asyncio.run(tools_for(deps).call("call_stats", {}))
    assert (stats["calls"], stats["nodes"]["confirm"], stats["last_nodes"]["offer_times"]) == (12, 5, 6)


def test_list_calls_has_no_names(deps):
    calls = asyncio.run(tools_for(deps).call("list_calls", {"limit": 3}))
    assert len(calls) == 3 and calls[0]["started_at"] > calls[1]["started_at"]
    assert "Kowalski" not in json.dumps(asyncio.run(tools_for(deps).call("list_calls", {})))


def test_a_scenario_is_run_on_the_draft_to_reproduce_and_on_the_proposal_to_prove(deps, runner):
    tools = tools_for(deps)

    async def go():
        await tools.call("write_scenario", RESCHEDULE)
        on_draft = await tools.call("run_scenarios", {"on": "draft", "ids": ["caller-who-wants-to-move-an-appointment"]})
        on_proposal = await tools.call("run_scenarios", {})
        return on_draft, on_proposal

    on_draft, on_proposal = asyncio.run(go())
    targets = [c.args[1].target for c in runner.run.call_args_list]
    assert targets[0] == "draft" and set(targets[1:]) == {"proposal"}
    assert on_draft["results"][0]["score"] == "3/3"
    # On the proposal: the four seeded scenarios plus the new one, and their results are kept.
    assert len(on_proposal["results"]) == 5
    assert "caller-who-wants-to-move-an-appointment" in tools.conversation.proposal.results



def test_a_copilot_run_is_stored_like_a_scenarios_tab_run(deps):
    tools = tools_for(deps)
    asyncio.run(tools.call("edit_text", FIX))
    result = asyncio.run(tools.call("run_scenarios", {"ids": ["booking"]}))

    run = deps.scenarios.get_run("scheduler", result["run_id"])
    assert (run["target"], run["status"]) == ("proposal", "done")
    assert MOVE_ON in prompt_of(run["graph"], "offer_times")
    assert [(p["scenario_id"], p["done"], p["of"]) for p in run["progress"]] == [("booking", 3, 3)]
    assert [r["passed"] for r in run["results"]] == [True]
    assert tools.conversation.proposal.results["booking"]["run_id"] == result["run_id"]


def test_a_copilot_run_that_breaks_is_stored_as_an_error(deps, runner):
    runner.run.side_effect = RuntimeError("caller model unavailable")
    tools = tools_for(deps)
    asyncio.run(tools.call("edit_text", FIX))
    # A broken runner is ours, not the Copilot's mistake, but it still comes back as a
    # result, so the conversation can go on.
    result = asyncio.run(tools.call("run_scenarios", {"ids": ["booking"]}))
    assert result == {"error": "The tool failed: caller model unavailable"}

    (run,) = [r for r in deps.scenarios.list_runs("scheduler") if r["target"] == "proposal"]
    assert (run["status"], run["error"]) == ("error", "caller model unavailable")


def test_scenarios_refuse_a_graph_with_errors(deps, runner):
    tools = tools_for(deps)
    asyncio.run(tools.call("remove_node", {"node": "confirm"}))
    result = asyncio.run(tools.call("run_scenarios", {}))
    assert result["error"].startswith("The graph has errors") and result["issues"]
    runner.run.assert_not_called()


def test_an_edit_drops_the_results_of_the_graph_before_it(deps):
    tools = tools_for(deps)
    asyncio.run(tools.call("edit_text", FIX))
    asyncio.run(tools.call("run_scenarios", {"ids": ["booking"]}))
    assert "booking" in tools.conversation.proposal.results

    asyncio.run(tools.call("update_agent", {"persona": "You are brief."}))
    assert tools.conversation.proposal.results == {}


def test_rewriting_a_scenario_drops_only_its_result(deps):
    tools = tools_for(deps)
    asyncio.run(tools.call("write_scenario", RESCHEDULE))
    asyncio.run(tools.call("run_scenarios", {"ids": ["booking", "caller-who-wants-to-move-an-appointment"]}))

    asyncio.run(tools.call("write_scenario", {**RESCHEDULE, "goal": "Move her appointment to Thursday."}))
    assert list(tools.conversation.proposal.results) == ["booking"]
    assert len(tools.conversation.proposal.scenarios) == 1


def test_propose_refuses_a_graph_with_errors(deps):
    tools = tools_for(deps)
    asyncio.run(tools.call("remove_node", {"node": "confirm"}))
    result = asyncio.run(tools.call("propose", {"summary": "Removes confirm."}))
    assert result["error"].startswith("The proposal has errors") and result["issues"]
    assert tools.conversation.proposal.summary is None


def test_propose_refuses_unknown_flagged_issues(deps):
    tools = tools_for(deps)
    asyncio.run(tools.call("edit_text", FIX))
    result = asyncio.run(tools.call("propose", {"summary": "x", "addresses": ["made-up"]}))
    assert "Unknown flagged issues" in result["error"]


def test_an_unknown_argument_is_a_mistake_for_the_model(deps):
    result = asyncio.run(tools_for(deps).call("get_graph", {"node": "greeting"}))
    assert "error" in result
