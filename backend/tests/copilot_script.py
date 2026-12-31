#
# A scripted OpenAI model for the Copilot's tests: responses built from the SDK's own
# types, handed out in order by a mocked client, and a scenario runner that passes.
#

import json
from unittest.mock import AsyncMock, MagicMock

from openai.types.responses import (
    Response,
    ResponseCompletedEvent,
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
    ResponseReasoningItem,
    ResponseTextDeltaEvent,
)

from scenarios import RunResult, ScenarioResult


def call(name: str, arguments: dict, call_id: str) -> ResponseFunctionToolCall:
    return ResponseFunctionToolCall(arguments=json.dumps(arguments), call_id=call_id, name=name, type="function_call")


def message(text: str) -> ResponseOutputMessage:
    content = [ResponseOutputText(text=text, type="output_text", annotations=[])]
    return ResponseOutputMessage(id="msg_1", content=content, role="assistant", status="completed", type="message")


def thought() -> ResponseReasoningItem:
    return ResponseReasoningItem(id="rs_1", summary=[], type="reasoning", encrypted_content="opaque")


async def stream(*items):
    """One streamed response: the text of its messages as deltas, then the finished response."""
    for item in items:
        if item.type == "message":
            for word in item.content[0].text.split(" "):
                yield ResponseTextDeltaEvent.model_construct(type="response.output_text.delta", delta=word + " ")
    yield ResponseCompletedEvent.model_construct(
        type="response.completed", response=Response.model_construct(output=list(items))
    )


def scripted(*responses: list) -> MagicMock:
    """A client whose `responses.create` answers with these responses, in order."""
    client = MagicMock()
    client.responses.create = AsyncMock(side_effect=[stream(*items) for items in responses])
    return client


def passing(scenario, choice, on_run_done=None):
    """A scenario run where all 3 calls pass, reporting progress like the real runner."""

    async def run():
        for _ in range(3):
            if on_run_done:
                await on_run_done()
        return ScenarioResult(scenario=scenario, runs=[RunResult(outcome="passed")] * 3)

    return run()
