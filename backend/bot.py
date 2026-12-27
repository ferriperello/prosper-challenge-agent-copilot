#
# Voice pipeline — Prosper Product Engineer Challenge
#
# The runnable voice agent: WebRTC transport + ElevenLabs STT/TTS + OpenAI LLM,
# driven by a Pipecat Flows node graph. This file is generic — it loads the agent
# the call names from storage, builds it via AgentBuilder and runs it.
#
#   stored agent  ->  AgentBuilder  ->  Pipecat Flows graph  ->  FlowManager
#
# The call body {agent_id, target} picks the agent; with none, the scheduler's
# latest version runs. Each node change goes to the browser over RTVI, and each
# call leaves a record under the agent.
#
# Run:  python bot.py   then open http://localhost:7860/client
#

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.workers.runner import WorkerRunner
from pipecat_flows import FlowManager

from agent_builder import AgentBuilder
from api import create_router
from runtime import CallRecorder, choose_agent
from storage import AgentStore, CallLog, seed_if_empty
from tools.scheduling import SlotCalendar, scheduling_tools

# Load .env next to this file, so the bot runs the same from the repo root or backend/.
load_dotenv(Path(__file__).parent / ".env", override=True)


# One calendar for the whole process, so bookings carry over from call to call.
# The week starts today, when the server starts.
TOOLS = scheduling_tools(SlotCalendar.week_from(date.today()))

# Agents, versions and layouts, and the call records, as JSON files. The data folder
# is the live store, ignored by git; it starts as a copy of the committed seed.
DATA = Path(__file__).parent / "data"
seed_if_empty(DATA, Path(__file__).parent / "seed")
STORE = AgentStore(DATA)
CALLS = CallLog(DATA)


transport_params = {
    "webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True),
}


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments) -> None:
    choice = choose_agent(STORE, runner_args.body)
    recorder = CallRecorder(choice)

    # A nested function reads `worker` when it runs, not when it's defined, so it
    # can use the worker created further down: `on_node` only runs during the call.
    async def on_node(name: str) -> None:
        recorder.node_entered(name)
        # The editor highlights this node while the call runs.
        await worker.rtvi.send_server_message({"type": "node_changed", "node": name})

    builder = AgentBuilder.from_dict(choice.graph, recorder.wrap_tools(TOOLS), on_node)
    config = builder.config
    logger.info(f"Starting '{choice.agent_id}' ({choice.target}) with {len(config.nodes)} nodes")

    stt = ElevenLabsRealtimeSTTService(api_key=os.environ["ELEVENLABS_API_KEY"])
    tts = ElevenLabsTTSService(
        api_key=os.environ["ELEVENLABS_API_KEY"],
        settings=ElevenLabsTTSService.Settings(voice=config.voice_id),
    )
    llm = OpenAILLMService(api_key=os.environ["OPENAI_API_KEY"], model=config.model)

    context = LLMContext()
    context_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            context_aggregator.user(),
            llm,
            tts,
            transport.output(),
            context_aggregator.assistant(),
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        idle_timeout_secs=runner_args.pipeline_idle_timeout_secs,
    )

    flow_manager = FlowManager(
        llm=llm,
        context_aggregator=context_aggregator,
        worker=worker,
        transport=transport,
    )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected — starting flow at initial node")
        await flow_manager.initialize(builder.build_initial_node())
        await on_node(config.initial_node)

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)
    await runner.run()

    # `run()` returns when the caller hangs up and when an end node ends the call.
    call_id = CALLS.record(choice.agent_id, recorder.finish(context.messages))
    logger.info(f"Call recorded as {call_id}")


async def bot(runner_args: RunnerArguments):
    """Entry point invoked by the Pipecat dev runner (and Pipecat Cloud)."""
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args)


if __name__ == "__main__":
    # `app` is the runner's FastAPI app; routes added before `main()` are served
    # next to the runner's own.
    from pipecat.runner.run import app, main

    app.include_router(create_router(STORE, TOOLS))
    main()
