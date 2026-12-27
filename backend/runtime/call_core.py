#
# CallCore: what every call builds around the agent, whether it's a voice call
# (bot.py) or a text call (text_call.py), so the two run the agent the same way.
#
#   stored graph  ->  AgentBuilder (tools wrapped by the recorder)
#                     OpenAI LLM service on the agent's model
#                     LLM context and its user and assistant aggregators
#                     FlowManager, once the caller has a worker
#
# Each call builds its own pipeline around these: audio in and out for a voice
# call, a turn tracker for a text call.
#

import os
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal, Optional

from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.base_transport import BaseTransport
from pipecat_flows import FlowManager

from agent_builder import AgentBuilder
from agent_builder.tool import Tool

from .choice import AgentChoice
from .recorder import CallRecorder

# How a call ended: an end node finished it, the caller hung up, or a text call
# hit its turn limit. `Literal[...]` is a type that allows only these strings.
EndedBy = Literal["agent", "caller", "turn_limit"]


class CallCore:
    """The agent's side of one call: builder, LLM, context, recorder and flow."""

    def __init__(
        self,
        choice: AgentChoice,
        tools: Mapping[str, Tool],
        on_node: Callable[[str], Awaitable[None]],
        user_params: Optional[LLMUserAggregatorParams] = None,
    ):
        self.recorder = CallRecorder(choice)
        self._on_node = on_node
        self.builder = AgentBuilder.from_dict(choice.graph, self.recorder.wrap_tools(tools), self._entered)
        config = self.builder.config
        self.llm = OpenAILLMService(
            api_key=os.environ["OPENAI_API_KEY"],
            settings=OpenAILLMService.Settings(model=config.model),
        )
        self.context = LLMContext()
        self.aggregators = LLMContextAggregatorPair(self.context, user_params=user_params)
        # A set comprehension, `{x for ...}`, builds a set: quick to ask "is it in here?".
        self._end_nodes = {node.name for node in config.nodes if node.end}

    def flow_manager(self, worker: PipelineWorker, transport: Optional[BaseTransport] = None) -> FlowManager:
        """The FlowManager for this call, on the worker that runs its pipeline."""
        return FlowManager(
            llm=self.llm,
            context_aggregator=self.aggregators,
            worker=worker,
            transport=transport,
        )

    async def start(self, flow_manager: FlowManager) -> None:
        """Enters the initial node. Call it once the pipeline runs."""
        await flow_manager.initialize(self.builder.build_initial_node())
        # The builder reports the nodes it moves to; the first one is entered here.
        await self._entered(self.builder.config.initial_node)

    def in_end_node(self) -> bool:
        """Whether the call is in a node that ends it once the bot's turn is over."""
        return self.recorder.last_node in self._end_nodes

    def finish(self, ended_by: EndedBy) -> dict:
        """The call record, with the transcript taken from the context."""
        return self.recorder.finish(self.context.messages, ended_by)

    async def _entered(self, name: str) -> None:
        self.recorder.node_entered(name)
        await self._on_node(name)
