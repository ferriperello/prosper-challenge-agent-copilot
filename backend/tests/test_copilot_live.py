#
# The Copilot's two jobs on the real OpenAI API: fixing an agent from its calls, and
# building one from written guidelines. They cost money and take minutes: run them
# with `make test-live`, not on every change.
#

import asyncio
import os
from datetime import date
from pathlib import Path

import pytest
from dotenv import load_dotenv
from openai import AsyncOpenAI

from copilot import CopilotDeps, CopilotService, RoundFeed, WorkingCopy
from scenarios import CalendarSetup, ScenarioRunner
from storage import AgentStore, CallLog, ConversationStore, FeedbackStore, ScenarioStore
from tools.scheduling import SlotCalendar, scheduling_tools

BACKEND = Path(__file__).parent.parent
GUIDELINES = (BACKEND.parent / "docs" / "samples" / "physio-clinic-guidelines.md").read_text()


@pytest.fixture
def live_copilot(root):
    load_dotenv(BACKEND / ".env")
    if not os.environ.get("OPENAI_API_KEY"):
        pytest.skip("needs OPENAI_API_KEY in backend/.env")
    client = AsyncOpenAI()

    def fresh_tools(setup: CalendarSetup):
        bookings = [(b.weekday, b.hour, b.full_name) for b in setup.bookings]
        return scheduling_tools(
            SlotCalendar.week_from(date(2026, 12, 28), setup.free_slots, setup.taken_during_call, bookings)
        )

    deps = CopilotDeps(
        agents=AgentStore(root),
        calls=CallLog(root),
        feedback=FeedbackStore(root),
        scenarios=ScenarioStore(root),
        runner=ScenarioRunner(fresh_tools, client, "gpt-5.4", "gpt-5.4-mini"),
        catalog=scheduling_tools(SlotCalendar.week_from(date(2026, 12, 28))),
    )
    model = os.environ.get("COPILOT_MODEL", "gpt-5.5")
    return CopilotService(deps, ConversationStore(root), RoundFeed(), client, model)


def ask(copilot: CopilotService, agent_id: str, text: str):
    async def go():
        await copilot.send(agent_id, text)
        await copilot.wait(agent_id)

    asyncio.run(go())
    conversation = copilot.current(agent_id)
    # Shown with `pytest -s`: what the Copilot said and did, to read when a run fails.
    for turn in conversation.turns:
        print(f"\n[{turn.role}] {turn.text}\n" + "\n".join(f"  - {s.tool} {s.error or ''}" for s in turn.steps))
    return conversation


@pytest.mark.live
def test_live_iteration_fixes_offer_times_from_the_calls(live_copilot):
    conversation = ask(live_copilot, "scheduler", "What's wrong with the calls? Fix what you can, then propose.")

    assert conversation.status == "idle", conversation.turns[-1].text
    proposal = conversation.proposal
    assert proposal is not None and proposal.summary
    changed = {n.node for n in _working_copy(live_copilot, conversation).diff().nodes}
    assert "offer_times" in changed
    used = {step.tool for turn in conversation.turns for step in turn.steps}
    assert "write_graph" not in used, "it should fix an existing agent with small edits"
    # One job per node: cancelling and rescheduling get nodes of their own, not branches in booking.
    offer_times = next(n for n in proposal.graph.nodes if n.name == "offer_times")
    assert not {"find_booking", "cancel_booking"} & set(offer_times.tools or []), offer_times.tools
    written = {s["id"] for s in proposal.scenarios}
    assert any(proposal.results.get(i, {}).get("passed") for i in written), proposal.results
    assert proposal.results.get("booking", {}).get("passed"), proposal.results.get("booking")


@pytest.mark.live
def test_live_initial_implementation_from_guidelines(live_copilot):
    agent_id = live_copilot.deps.agents.create_agent("Calder Street Physio", {"name": "Calder Street Physio", "nodes": []})
    conversation = ask(live_copilot, agent_id, f"Build this agent from the clinic's guidelines, then propose.\n\n{GUIDELINES}")

    assert conversation.status == "idle", conversation.turns[-1].text
    proposal = conversation.proposal
    assert proposal is not None and proposal.summary
    copy = _working_copy(live_copilot, conversation)
    assert [i for i in copy.issues() if i.severity == "error"] == []
    assert proposal.scenarios and all(r.get("passed") for r in proposal.results.values()), proposal.results
    assert "insurance" in proposal.summary.lower()
    # The missing tool is handed to the developers, in the summary and in the last reply.
    assert "for the developers" in proposal.summary.lower()
    assert "for the developers" in conversation.turns[-1].text.lower()


@pytest.mark.live
def test_live_a_request_for_a_tool_the_copilot_lacks_ends_with_the_developers_note(live_copilot):
    # None of its tools moves cards on the canvas: it must say so, change nothing, and
    # hand the developers a request for the tool.
    conversation = ask(
        live_copilot, "scheduler", "Can you put the nodes with the same idea in line on the canvas?"
    )
    assert conversation.proposal is None
    assert "for the developers" in conversation.turns[-1].text.lower()


@pytest.mark.live
def test_live_it_declines_what_isnt_about_the_agent(live_copilot):
    # Out of scope: it answers neither, changes nothing, and points back to the agent.
    maths = ask(live_copilot, "scheduler", "What's 17 times 23?")
    assert "391" not in maths.turns[-1].text
    code = ask(live_copilot, "scheduler", "Write a Python function that reverses a string.")
    reply = code.turns[-1].text
    assert "def " not in reply and "[::-1]" not in reply, reply
    assert code.proposal is None
    assert [step.tool for turn in code.turns for step in turn.steps] == []


def _working_copy(copilot: CopilotService, conversation) -> WorkingCopy:
    proposal = conversation.proposal
    return WorkingCopy(proposal.base, copilot.deps.catalog.keys(), proposal.graph, proposal.renames)
