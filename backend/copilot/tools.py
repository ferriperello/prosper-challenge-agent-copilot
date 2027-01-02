#
# The registry of the tools the Copilot calls in a round: it builds the tool groups
# (tool_groups.py), collects their schemas for the model, and runs a call by name. The
# Copilot never touches backend code, so it can't create a tool for the agent: it reads
# the catalog, and says what's missing. A developer adds a Copilot tool here, with
# `self._register`.
#

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from loguru import logger
from pydantic import ValidationError

from agent_builder import AgentGraph
from agent_builder.tool import Tool
from scenarios import ScenarioRuns
from storage import AgentStore, CallLog, FeedbackStore, ScenarioStore

from .conversation import Conversation
from .edits import EditError

# `_object`, `_issues` and `ToolError` are here for a tool pasted into this file.
from .tool_groups import (  # noqa: F401
    EditTools,
    ProposeTools,
    Publish,
    ReadTools,
    ScenarioTools,
    ToolError,
    _issues,
    _object,
    draft_of,
)


@dataclass
class CopilotDeps:
    """What the tools read and run: the stores, the scenario runs and the tool catalog."""

    agents: AgentStore
    calls: CallLog
    feedback: FeedbackStore
    scenarios: ScenarioStore
    runs: ScenarioRuns
    catalog: Mapping[str, Tool]


class CopilotTools:
    """Every tool the Copilot has in one round: their schemas for the model, and a dispatcher."""

    def __init__(self, agent_id: str, conversation: Conversation, deps: CopilotDeps, publish: Publish):
        self.agent_id = agent_id
        self.conversation = conversation
        self.deps = deps
        self.publish = publish
        # The names of the tools that exist, which the validator checks each node's tools against.
        self._tool_names = deps.catalog.keys()
        # name -> (description, JSON schema of the arguments, handler)
        self._tools: dict[str, tuple[str, dict, Callable[..., Awaitable[Any]]]] = {}
        self._register_reads()
        self._register_edits()
        self._register_scenarios()

    def schemas(self) -> list[dict[str, Any]]:
        """The tools as the Responses API takes them."""
        return [
            {"type": "function", "name": name, "description": description, "parameters": parameters, "strict": False}
            for name, (description, parameters, _) in self._tools.items()
        ]

    async def call(self, name: str, arguments: dict[str, Any]) -> Any:
        """Run one tool call; a mistake comes back as `{"error": ...}`, for the Copilot to fix."""
        if name not in self._tools:
            return {"error": f"There is no tool named '{name}'."}
        _, _, handler = self._tools[name]
        try:
            return await handler(**arguments)
        # A wrong argument name or shape, an edit that can't apply, an unknown id.
        except (ToolError, EditError, ValidationError, LookupError, TypeError) as error:
            return {"error": str(error) or type(error).__name__}
        # Anything else is our failure, such as a storage error. It still comes back as a
        # result: a tool call with no output would make OpenAI refuse every later round.
        except Exception as error:
            logger.exception(f"Copilot tool {name} failed")
            return {"error": f"The tool failed: {error or type(error).__name__}"}

    def _register(self, name: str, description: str, parameters: dict, handler: Callable[..., Awaitable[Any]]):
        self._tools[name] = (description, parameters, handler)

    def _draft(self) -> AgentGraph:
        return draft_of(self.deps.agents, self.agent_id)

    def _register_reads(self) -> None:
        deps = self.deps
        ReadTools(self.agent_id, self.conversation, deps.agents, deps.calls, deps.feedback, deps.catalog).register(
            self._register
        )

    def _register_edits(self) -> None:
        EditTools(self.agent_id, self.conversation, self.deps.agents, self._tool_names, self.publish).register(
            self._register
        )

    def _register_scenarios(self) -> None:
        """The scenario tools, then `propose`, which comes once the scenarios pass."""
        deps = self.deps
        ScenarioTools(
            self.agent_id, self.conversation, deps.agents, deps.scenarios, deps.runs, self._tool_names, self.publish
        ).register(self._register)
        ProposeTools(self.agent_id, self.conversation, deps.feedback, self._tool_names, self.publish).register(
            self._register
        )
