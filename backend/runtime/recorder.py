#
# CallRecorder: gathers what happens in one call, and turns it into the
# record that `CallLog` stores.
#
#   nodes visited, in order   <- node_entered(), from the builder's on_node
#   tool calls with results   <- the tools from wrap_tools()
#   transcript                <- the LLM context's messages, at the end
#   how the call ended        <- the call, at the end
#

# `dataclasses.replace` copies a dataclass instance with some fields changed;
# it works on frozen dataclasses, which can't be changed in place.
import json
from dataclasses import replace
from datetime import datetime, timezone
from typing import Mapping, Optional

from agent_builder.tool import Tool

from .choice import AgentChoice


class CallRecorder:
    """The record of one call, built while it runs."""

    def __init__(self, choice: AgentChoice):
        self._choice = choice
        self._started_at = _now()
        self._nodes: list[str] = []
        self._tool_calls: list[dict] = []

    def node_entered(self, name: str) -> None:
        """Note that the call moved to the node `name`."""
        self._nodes.append(name)

    # `@property` makes a method read like an attribute: `recorder.last_node`, no ().
    @property
    def last_node(self) -> Optional[str]:
        """The node the call is in, or `None` before the first one."""
        return self._nodes[-1] if self._nodes else None

    def wrap_tools(self, tools: Mapping[str, Tool]) -> dict[str, Tool]:
        """The same tools, each noting its arguments and result here before returning."""
        # Tools reach the recorder by wrapping `Tool.run`, so the builder needs no tool hook.
        # `{k: v for ...}` is a dict comprehension: it builds a new dict in one expression.
        return {name: replace(tool, run=self._recording(tool)) for name, tool in tools.items()}

    def _recording(self, tool: Tool):
        # A function defined inside a method keeps access to `tool` and `self`
        # after the method returns (a closure).
        def run(args: dict) -> dict:
            result = tool.run(args)
            self._tool_calls.append({"tool": tool.name, "args": args, "result": result})
            return result

        return run

    def finish(self, messages: list, ended_by: str) -> dict:
        """The call record: agent, target, version or graph copy, times, how it ended,
        nodes, tool calls, transcript.

        `ended_by` is "agent" (an end node finished it), "caller" (the caller hung up)
        or "turn_limit" (a text call that never ended by itself).
        """
        choice = self._choice
        record = {"agent_id": choice.agent_id, "target": choice.target}
        # A version can be read again from storage; a draft changes, so the record keeps a copy.
        if choice.target == "latest":
            record["version"] = choice.version
        else:
            record["graph"] = choice.graph
        record.update(
            started_at=self._started_at,
            ended_at=_now(),
            ended_by=ended_by,
            nodes=self._nodes,
            tool_calls=self._tool_calls,
            transcript=transcript(messages),
        )
        return record


def transcript(messages: list) -> list[dict]:
    """The call in order: the user's and the bot's text turns, and each function the
    bot called (a tool or a move to another node) with its arguments and result.

    Text turns are {"role": "user" | "assistant", "text": ...}; function calls are
    {"role": "function_call", "function": ..., "args": {...}, "result": ... or None}.
    Node prompts are left out.
    """
    turns = []
    # Function calls by their id, so a result found later fills in its call.
    calls: dict[str, dict] = {}
    for message in messages:
        # Service-specific messages are objects, not dicts; they carry no turn.
        # `isinstance(x, dict)` checks the type of a value at run time.
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        if role in ("user", "assistant"):
            text = _text(message.get("content"))
            if text:
                turns.append({"role": role, "text": text})
        # `or []` stands in an empty list when the key is missing or None.
        for tool_call in message.get("tool_calls") or []:
            function = tool_call.get("function", {})
            call = {
                "role": "function_call",
                "function": function.get("name"),
                "args": _parsed(function.get("arguments")) or {},
                "result": None,
            }
            calls[tool_call.get("id")] = call
            turns.append(call)
        if role in ("tool", "developer"):
            _fill_result(calls, message)
    return turns


def _fill_result(calls: dict[str, dict], message: dict) -> None:
    """Set a call's result from a tool or developer message that carries one.

    Pipecat runs functions as async tasks: the tool message only says the task is
    running, and the result comes later as a developer message with the same
    tool_call_id. A plain tool message holds the result itself.
    """
    content = _parsed(message.get("content"))
    if not isinstance(content, dict):
        content = None
    if message["role"] == "tool":
        call = calls.get(message.get("tool_call_id") or (content or {}).get("tool_call_id"))
        if call is not None and (content or {}).get("type") != "async_tool":
            call["result"] = content if content is not None else message.get("content")
        return
    # A developer message is a node prompt, unless it's an async task's final result.
    if content and content.get("type") == "async_tool" and content.get("status") == "finished":
        call = calls.get(content.get("tool_call_id"))
        if call is not None:
            call["result"] = _parsed(content.get("result"))


def _parsed(value):
    """A JSON string as data; anything else, or text that isn't JSON, as it is."""
    if not isinstance(value, str):
        return value
    # `try`/`except` runs the `except` block when the `try` block raises that exception.
    try:
        return json.loads(value)
    except ValueError:
        return value


def _text(content) -> str:
    # Content is either a string, or a list of parts such as {"type": "text", "text": "..."}.
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text").strip()
    # An assistant message that only calls a tool has no content.
    return ""


def _now() -> str:
    # ISO 8601 in UTC, to the second, such as "2026-12-27T16:30:05+00:00".
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
