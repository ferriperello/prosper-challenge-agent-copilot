#
# One round: the Copilot answers your message, calling tools until it replies
# without any. Our own loop on the `openai` SDK's Responses API, so every step can
# be stored, streamed and tested.
#
# `store=False`: OpenAI keeps no conversation state between requests. The model's
# items (its encrypted reasoning, tool calls and their results) are kept in the
# conversation and sent back on every step, so it reasons across the round.
#

import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from .conversation import Conversation, ToolStep, Turn
from .tools import CopilotTools, Publish

# The most tool steps in one round. At the limit, one last request without tools asks the
# Copilot for a summary of where it stopped, and the proposal stays as it is.
MAX_STEPS = 60

# Tool results of earlier rounds longer than this many characters are replaced by
# `TRIMMED_OUTPUT` when a new round starts. An edit's issues fit; a graph dump doesn't.
MAX_EARLIER_OUTPUT = 2000
TRIMMED_NOTE = (
    "This result, from an earlier message, was removed to keep the conversation short. "
    "Call the tool again if you need it."
)
TRIMMED_OUTPUT = json.dumps({"trimmed": TRIMMED_NOTE})

INSTRUCTIONS = (Path(__file__).parent / "prompt.md").read_text()

LIMIT_NOTE = (
    f"You have used the {MAX_STEPS} tool steps a round allows. Don't call more tools. Tell the user "
    "where you stopped: what you found, what the proposal changes so far, and what is left to do."
)


class CopilotError(Exception):
    """The model's request failed, or its stream ended without a response."""


async def run_round(
    conversation: Conversation,
    message: str,
    client: AsyncOpenAI,
    model: str,
    tools: CopilotTools,
    publish: Publish,
    save: Callable[[], None],
) -> None:
    """Answer `message`: send the conversation and tools, run the tool calls, repeat.

    Each step is published, appended to `conversation`, and saved, so a reload sees it.
    """
    _answer_open_calls(conversation.items)
    _trim_earlier_outputs(conversation.items)
    conversation.items.append({"role": "user", "content": message})
    steps: list[ToolStep] = []
    text = ""
    for step in range(MAX_STEPS + 1):
        at_limit = step == MAX_STEPS
        if at_limit:
            conversation.items.append({"role": "developer", "content": LIMIT_NOTE})
        response = await _respond(client, model, conversation.items, tools.schemas(), at_limit, publish)
        conversation.items.extend(_as_input(item) for item in response.output)
        calls = [item for item in response.output if item.type == "function_call"]
        if not calls or at_limit:
            text = response.output_text
            break
        for call in calls:
            steps.append(await _run_tool(call, tools, publish))
            conversation.items.append(
                {"type": "function_call_output", "call_id": call.call_id, "output": json.dumps(steps[-1].result)}
            )
        save()
    conversation.turns.append(Turn(role="assistant", text=text, steps=steps, at=_now()))


async def _respond(client: AsyncOpenAI, model: str, items: list, schemas: list, at_limit: bool, publish: Publish):
    """One request, streamed: text is published as it's written; returns the finished response."""
    stream = await client.responses.create(
        model=model,
        instructions=INSTRUCTIONS,
        # A copy: the conversation's list keeps growing after this request is sent.
        input=list(items),
        tools=schemas,
        # At the limit the tools stay listed, so earlier tool calls make sense, but none may be called.
        tool_choice="none" if at_limit else "auto",
        store=False,
        include=["reasoning.encrypted_content"],
        stream=True,
    )
    response = None
    # `async for` reads the stream's events as they arrive.
    async for event in stream:
        if event.type == "response.output_text.delta":
            await publish("text", {"delta": event.delta})
        elif event.type == "response.completed":
            response = event.response
        elif event.type in ("response.failed", "response.incomplete", "error"):
            raise CopilotError(f"The model's response failed: {event.type}")
    if response is None:
        raise CopilotError("The model's stream ended without a response.")
    return response


async def _run_tool(call: Any, tools: CopilotTools, publish: Publish) -> ToolStep:
    try:
        arguments = json.loads(call.arguments or "{}")
    except json.JSONDecodeError:
        arguments = None
    await publish("tool_call", {"call_id": call.call_id, "tool": call.name, "arguments": arguments or {}})
    if not isinstance(arguments, dict):
        result: Any = {"error": "The arguments weren't a JSON object."}
    else:
        result = await tools.call(call.name, arguments)
    await publish("tool_result", {"call_id": call.call_id, "tool": call.name, "result": result})
    error = result.get("error") if isinstance(result, dict) else None
    return ToolStep(call_id=call.call_id, tool=call.name, arguments=arguments or {}, result=result, error=error)


def _answer_open_calls(items: list[dict]) -> None:
    """Give an output to every tool call a failed round left without one.

    OpenAI refuses a conversation with a tool call that has no output, so without this
    every round after the failure would fail too.
    """
    # A set comprehension: the call ids that already have an output.
    answered = {item["call_id"] for item in items if item.get("type") == "function_call_output"}
    for item in list(items):
        if item.get("type") == "function_call" and item["call_id"] not in answered:
            output = {"error": "The round stopped before this tool finished."}
            items.append({"type": "function_call_output", "call_id": item["call_id"], "output": json.dumps(output)})


def _trim_earlier_outputs(items: list[dict]) -> None:
    """Shorten the long tool results of earlier rounds, before a new round starts.

    Every step sends the whole conversation back, so old graph dumps and transcripts
    would be paid for again on every step of every later round, and a long conversation
    would outgrow the model's context. The current round's results stay whole.
    """
    for item in items:
        if item.get("type") == "function_call_output" and len(item["output"]) > MAX_EARLIER_OUTPUT:
            item["output"] = TRIMMED_OUTPUT


def _as_input(item: Any) -> dict:
    """An output item as the next request's input: the same item, without empty fields."""
    return item.model_dump(exclude_none=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

