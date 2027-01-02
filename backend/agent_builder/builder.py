#
# AgentBuilder — loads a declarative agent (JSON / dict) and compiles its node
# graph into Pipecat Flows objects.
#
#   JSON  ->  AgentConfig (validated)  ->  Pipecat Flows NodeConfig graph
#
# This is the seam between "agent as data" (what the Phase 2 Composer produces)
# and "agent as a running conversation" (what bot.py executes). Keeping the
# compile + validation here means bot.py never touches the graph internals.
#

import json
from pathlib import Path
from typing import Awaitable, Callable, Mapping, Optional, Union

from loguru import logger
from pipecat_flows import FlowManager, FlowsFunctionSchema, NodeConfig

from .schema import AgentConfig, Edge, Node
from .tool import Tool
from .validation import Issue, check_content, check_graph, check_shape, has_errors


# `class X(ValueError)` makes X a subclass of ValueError, so existing
# `except ValueError` handlers still catch it.
class InvalidAgentError(ValueError):
    """Raised when an agent with errors is built; carries every issue found."""

    def __init__(self, issues: list[Issue]):
        # `super().__init__(...)` runs the parent class's constructor, which sets the message.
        super().__init__("; ".join(i.message for i in issues if i.severity == "error"))
        self.issues = issues


class AgentBuilder:
    """Builds a runnable Pipecat Flows graph from a declarative AgentConfig."""

    # `Mapping[str, Tool]` is any read-only dict-like object from names to tools.
    # `on_node`, when given, is awaited with the target's name on every
    # transition, before the call moves there. The caller reports the initial node.
    def __init__(
        self,
        config: AgentConfig,
        tools: Mapping[str, Tool],
        on_node: Optional[Callable[[str], Awaitable[None]]] = None,
    ):
        # An AgentBuilder exists only for a graph without errors.
        issues = check_graph(config, tools.keys())
        if has_errors(issues):
            raise InvalidAgentError(issues)
        self.config = config
        self._nodes_by_name = {n.name: n for n in config.nodes}
        # The caller builds the tools once and passes them in.
        self._tools = tools
        self._on_node = on_node

    # ---- loading -----------------------------------------------------------
    @classmethod
    def from_dict(
        cls,
        data: dict,
        tools: Mapping[str, Tool],
        on_node: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> "AgentBuilder":
        # Shape errors stop here, before from_dict can raise KeyError; content errors
        # too, since OpenAI would refuse them once the call starts.
        issues = check_shape(data) + check_content(data)
        if has_errors(issues):
            raise InvalidAgentError(issues)
        return cls(AgentConfig.from_dict(data), tools, on_node)

    @classmethod
    def from_json(cls, path: Union[str, Path], tools: Mapping[str, Tool]) -> "AgentBuilder":
        data = json.loads(Path(path).read_text())
        return cls.from_dict(data, tools)

    # ---- compilation -------------------------------------------------------
    def build_initial_node(self) -> NodeConfig:
        """Return the entry NodeConfig; downstream nodes are built lazily on transition."""
        return self._make_node(self._nodes_by_name[self.config.initial_node])

    def _make_node(self, node: Node) -> NodeConfig:
        node_config: NodeConfig = {
            "name": node.name,
            "role_message": node.role_message or self.config.persona,
            "task_messages": node.task_messages,
            "functions": [self._make_edge_function(edge) for edge in node.edges]
            + [self._make_tool_function(self._tools[name]) for name in node.tools],
        }
        if node.pre_actions:
            node_config["pre_actions"] = node.pre_actions
        # Explicit post_actions win; otherwise a terminal node ends the call.
        if node.post_actions:
            node_config["post_actions"] = node.post_actions
        elif node.end:
            node_config["post_actions"] = [{"type": "end_conversation"}]
        return node_config

    def _make_edge_function(self, edge: Edge) -> FlowsFunctionSchema:
        async def handler(args: dict, flow_manager: FlowManager):
            # Persist what the caller gave us so later nodes can use it.
            flow_manager.state.update(args)
            logger.info(f"[{edge.function}] -> {edge.target} | collected: {args}")
            next_node = self._make_node(self._nodes_by_name[edge.target])
            if self._on_node:
                await self._on_node(edge.target)
            return {"status": "success", **args}, next_node

        return FlowsFunctionSchema(
            name=edge.function,
            description=edge.description,
            properties=edge.properties,
            required=edge.required,
            handler=handler,
        )

    def _make_tool_function(self, tool: Tool) -> FlowsFunctionSchema:
        async def handler(args: dict, flow_manager: FlowManager):
            result = tool.run(args)
            logger.info(f"[{tool.name}] {args} -> {result}")
            # Returning None as the next node keeps the call in the current node.
            return result, None

        return FlowsFunctionSchema(
            name=tool.name,
            description=tool.description,
            properties=tool.properties,
            required=tool.required,
            handler=handler,
        )
