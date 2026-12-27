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
    """The user's and the bot's text turns, in order; node prompts and tool calls are left out."""
    turns = []
    for message in messages:
        # Service-specific messages are objects, not dicts; they carry no turn.
        # `isinstance(x, dict)` checks the type of a value at run time.
        if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
            continue
        text = _text(message.get("content"))
        if text:
            turns.append({"role": message["role"], "text": text})
    return turns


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
