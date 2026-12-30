#
# A call in text: the agent runs on the same runtime as a voice call (AgentBuilder,
# FlowManager, the OpenAI LLM service, the tools), in a pipeline with no transport,
# speech-to-text or text-to-speech. A caller answers each bot turn in text.
#
#   caller turn  ->  user aggregator  ->  llm  ->  TurnTracker  ->  assistant aggregator
#
# Caller turns go in as `LLMMessagesAppendFrame`s, the way the editor's typed turns
# reach a voice call. With no audio, a bot turn is complete as soon as its text is,
# so the caller answers at once.
#

import asyncio
from collections.abc import Mapping
from typing import Optional, Protocol

from pipecat.frames.frames import (
    Frame,
    FunctionCallResultFrame,
    FunctionCallsStartedFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMMessagesAppendFrame,
    LLMTextFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.workers.runner import WorkerRunner

from agent_builder.tool import Tool

from .call_core import CallCore, EndedBy
from .choice import AgentChoice

# The most caller turns a text call takes before it's stopped. A call that reaches
# it never ended by itself, which a scenario counts as a failure.
DEFAULT_MAX_TURNS = 20

# How long an end node's last turn may take to close the call. Flows ends it as
# soon as the turn is over; this only guards against a call that hangs.
END_GRACE_SECS = 10

# How long the bot may take to answer one turn before the call counts as broken.
TURN_TIMEOUT_SECS = 60


class TextCallError(RuntimeError):
    """The call couldn't run to an end: the pipeline reported an error (such as an
    LLM API failure), or the bot stopped answering. Says nothing about the agent."""


class Caller(Protocol):
    """Who answers the agent in a text call: a script in tests, an LLM in scenarios.

    A `Protocol` describes the methods a type must have, without a shared base class:
    any class with a matching `reply` is a `Caller`.
    """

    async def reply(self, bot_turn: str) -> Optional[str]:
        """The caller's next turn after the bot's, or `None` to hang up."""
        ...


class ScriptedCaller:
    """A caller that says fixed lines in order, then hangs up."""

    def __init__(self, lines: list[str]):
        # `iter` makes an iterator over the list, so each `next` returns the next line.
        self._lines = iter(lines)

    async def reply(self, bot_turn: str) -> Optional[str]:
        # `next(iterator, None)` returns `None` once the lines run out, instead of raising.
        return next(self._lines, None)


class TurnTracker(FrameProcessor):
    """Sits after the LLM, and says when the bot's turn is complete.

    A response that calls functions (a tool or an edge) ends with an empty
    `LLMFullResponseEndFrame`, and the LLM runs again once their results are back.
    So a turn is complete at the end of a response that called no function, with no
    function call still waiting for its result.

    `last_turn` is the bot's text in the last complete turn, across the responses
    it took.
    """

    def __init__(self):
        super().__init__()
        self.turn_done = asyncio.Event()
        self.last_turn = ""
        self._text: list[str] = []
        self._pending = 0
        self._called = False

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMFullResponseStartFrame):
            self._called = False
        elif isinstance(frame, FunctionCallsStartedFrame):
            self._called = True
            self._pending += len(frame.function_calls)
        elif isinstance(frame, FunctionCallResultFrame):
            self._pending -= 1
        elif isinstance(frame, LLMTextFrame):
            self._text.append(frame.text)
        elif isinstance(frame, LLMFullResponseEndFrame) and not self._called and self._pending == 0:
            self.last_turn = "".join(self._text).strip()
            self._text = []
            self.turn_done.set()
        await self.push_frame(frame, direction)


async def run_text_call(
    choice: AgentChoice,
    tools: Mapping[str, Tool],
    caller: Caller,
    *,
    max_turns: int = DEFAULT_MAX_TURNS,
) -> dict:
    """Runs the chosen graph against `caller` in text, and returns the call record.

    The record has the shape a voice call's has. Its `ended_by` says how the call
    ended: "agent" when an end node's turn is done (that turn is never answered),
    "caller" when the caller hangs up, "turn_limit" after `max_turns` caller turns.
    """

    async def on_node(name: str) -> None:
        # The recorder notes each node; a text call has no browser to tell.
        pass

    core = CallCore(choice, tools, on_node)
    tracker = TurnTracker()
    pipeline = Pipeline([core.aggregators.user(), core.llm, tracker, core.aggregators.assistant()])
    # No browser, so no RTVI; no audio, so no idle timeout: the caller always answers.
    worker = PipelineWorker(pipeline, enable_rtvi=False, idle_timeout_secs=None)
    flow_manager = core.flow_manager(worker)

    started = asyncio.Event()
    # An error frame doesn't always stop the pipeline; the bot just never answers.
    # The conversation watches for it and stops the call.
    failed = asyncio.Event()
    errors: list[str] = []

    @worker.event_handler("on_pipeline_started")
    async def on_pipeline_started(worker, frame):
        started.set()

    @worker.event_handler("on_pipeline_error")
    async def on_pipeline_error(worker, frame):
        errors.append(str(frame.error))
        failed.set()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    # `create_task` starts the runner in the background; this function goes on.
    running = asyncio.create_task(runner.run())
    await started.wait()
    await core.start(flow_manager)

    try:
        ended_by = await _converse(core, tracker, worker, running, failed, caller, max_turns)
    finally:
        # `finally` runs whether `_converse` returned or raised, so the call never lingers.
        if not running.done():
            await worker.cancel()
        await running
    if errors:
        raise TextCallError("; ".join(errors))
    return core.finish(ended_by)


async def _converse(
    core: CallCore,
    tracker: TurnTracker,
    worker: PipelineWorker,
    running: asyncio.Task,
    failed: asyncio.Event,
    caller: Caller,
    max_turns: int,
) -> EndedBy:
    """Answers each bot turn with the caller's, until the call ends; says how it ended.

    Raises `TextCallError` when the bot doesn't answer within `TURN_TIMEOUT_SECS`.
    Returns at once when `failed` is set; the caller reports the error.
    """
    turns = 0
    while True:
        turn = asyncio.create_task(tracker.turn_done.wait())
        failure = asyncio.create_task(failed.wait())
        # Waits for whichever comes first: the bot's turn is done, the call ended, or
        # the pipeline failed. `wait` returns the finished tasks first.
        done, _ = await asyncio.wait(
            {turn, failure, running}, timeout=TURN_TIMEOUT_SECS, return_when=asyncio.FIRST_COMPLETED
        )
        turn.cancel()
        failure.cancel()
        if failed.is_set():
            return "agent"
        if running.done():
            return "agent"
        if not done:
            raise TextCallError(f"the bot didn't answer within {TURN_TIMEOUT_SECS} s")
        tracker.turn_done.clear()

        if core.in_end_node():
            # The end node's turn is over, and Flows is closing the call: never answer it.
            # `shield` keeps `wait_for`'s timeout from cancelling the runner itself.
            try:
                await asyncio.wait_for(asyncio.shield(running), END_GRACE_SECS)
            except asyncio.TimeoutError:
                pass
            return "agent"
        if turns == max_turns:
            return "turn_limit"

        line = await caller.reply(tracker.last_turn)
        if line is None:
            return "caller"
        turns += 1
        # The same frame the editor's typed turns become: a user message, then an LLM run.
        await worker.queue_frame(LLMMessagesAppendFrame([{"role": "user", "content": line}], run_llm=True))
