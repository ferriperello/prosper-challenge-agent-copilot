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

import inspect
import os
from datetime import date, timedelta
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger
from openai import AsyncOpenAI

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_response_universal import LLMUserAggregatorParams
from pipecat.processors.frameworks.rtvi import RTVIFunctionCallReportLevel, RTVIObserverParams
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.workers.runner import WorkerRunner

from api import create_call_router, create_copilot_router, create_router, create_scenario_router
import copilot.tools
from copilot import CopilotDeps, CopilotService, RoundFeed
from runtime import CallCore, choose_agent
from scenarios import CalendarSetup, ScenarioRunner, ScenarioRuns
from storage import AgentStore, CallLog, ConversationStore, FeedbackStore, ScenarioStore, seed_if_empty
from tools.scheduling import SlotCalendar, scheduling_tools

# Load .env next to this file, so the bot runs the same from the repo root or backend/.
load_dotenv(Path(__file__).parent / ".env", override=True)


# One calendar for the whole process, so bookings carry over from call to call.
# The week starts tomorrow, so no call is offered a time earlier today that has passed.
TOOLS = scheduling_tools(SlotCalendar.week_from(date.today() + timedelta(days=1)))


def fresh_tools(setup: CalendarSetup) -> dict:
    """New tools on a calendar of their own, for one scenario run: runs never book on
    the shared calendar above, nor on each other's."""
    bookings = [(b.weekday, b.hour, b.full_name) for b in setup.bookings]
    calendar = SlotCalendar.week_from(date.today(), setup.free_slots, setup.taken_during_call, bookings)
    return scheduling_tools(calendar)

# Agents, versions and layouts, call records, scenarios and flagged issues, as JSON files. The data folder
# is the live store, ignored by git; it starts as a copy of the committed seed.
DATA = Path(__file__).parent / "data"
seed_if_empty(DATA, Path(__file__).parent / "seed")
STORE = AgentStore(DATA)
CALLS = CallLog(DATA)
SCENARIOS = ScenarioStore(DATA)
# Runs are tasks in this process: any still marked running were cut short by a restart.
SCENARIOS.stop_unfinished_runs()
FEEDBACK = FeedbackStore(DATA)

OPENAI = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])

# The simulated caller and the judge of scenario runs; their model is set in .env.
RUNNER = ScenarioRunner(
    fresh_tools,
    OPENAI,
    caller_model=os.environ.get("CALLER_MODEL", "gpt-5.4"),
    judge_model=os.environ.get("JUDGE_MODEL", "gpt-5.4-mini"),
)

# Runs of scenarios, stored as they go, for the Scenarios tab and the Copilot alike.
RUNS = ScenarioRuns(SCENARIOS, RUNNER)

# The Agent Copilot: its conversations, rounds and proposals; its model is set in .env.
COPILOT = CopilotService(
    CopilotDeps(agents=STORE, calls=CALLS, feedback=FEEDBACK, scenarios=SCENARIOS, runs=RUNS, catalog=TOOLS),
    ConversationStore(DATA),
    RoundFeed(),
    OPENAI,
    model=os.environ.get("COPILOT_MODEL", "gpt-5.5"),
)


transport_params = {
    "webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True),
}


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments) -> None:
    choice = choose_agent(STORE, runner_args.body)

    # The node the call is in, for a browser that becomes ready after the call entered it.
    current_node: str | None = None

    # A nested function reads `worker` when it runs, not when it's defined, so it
    # can use the worker created further down: `on_node` only runs during the call.
    async def on_node(name: str) -> None:
        # `nonlocal` lets this nested function assign `current_node` in `run_bot`;
        # without it, the assignment would create a new local variable instead.
        nonlocal current_node
        current_node = name
        # The editor highlights this node while the call runs.
        await worker.rtvi.send_server_message({"type": "node_changed", "node": name})

    # The agent's side of the call (builder, LLM, context, recorder) is built the same
    # way for text calls; this file adds the audio around it.
    core = CallCore(
        choice,
        TOOLS,
        on_node,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )
    config = core.builder.config
    logger.info(f"Starting '{choice.agent_id}' ({choice.target}) with {len(config.nodes)} nodes")

    stt = ElevenLabsRealtimeSTTService(api_key=os.environ["ELEVENLABS_API_KEY"])
    tts = ElevenLabsTTSService(
        api_key=os.environ["ELEVENLABS_API_KEY"],
        settings=ElevenLabsTTSService.Settings(voice=config.voice_id),
    )

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            core.aggregators.user(),
            core.llm,
            tts,
            transport.output(),
            core.aggregators.assistant(),
        ]
    )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        # RTVI reports a function call to the browser with only its id by default.
        # FULL adds its name, arguments and result, so the editor's call panel can show
        # tool calls and transitions in the transcript. `{"*": ...}` sets the level for
        # every function. Only the editor's test calls use RTVI; phone calls don't.
        rtvi_observer_params=RTVIObserverParams(function_call_report_level={"*": RTVIFunctionCallReportLevel.FULL}),
        idle_timeout_secs=runner_args.pipeline_idle_timeout_secs,
    )

    # The browser can receive messages only once it says it's ready, which comes after
    # the WebRTC connection exists. The initial node is entered on connection, so it's
    # sent again then; otherwise the editor would highlight nothing until the first move.
    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        if current_node:
            await rtvi.send_server_message({"type": "node_changed", "node": current_node})

    flow_manager = core.flow_manager(worker, transport)

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected — starting flow at initial node")
        await core.start(flow_manager)

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)
    await runner.run()

    # `run()` returns when the caller hangs up and when an end node ends the call;
    # a call that stopped in an end node was ended by the agent.
    ended_by = "agent" if core.in_end_node() else "caller"
    call_id = CALLS.record(choice.agent_id, core.finish(ended_by))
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
    app.include_router(create_scenario_router(STORE, SCENARIOS, RUNS, TOOLS.keys()))
    app.include_router(create_call_router(CALLS, FEEDBACK))
    app.include_router(create_copilot_router(COPILOT))

    # The demo pastes the `arrange_nodes` tool into copilot/tools.py. Warn while it's
    # there, so it's taken out before a commit. `inspect.getsource` reads a module's
    # source file as one string.
    if "arrange_nodes" in inspect.getsource(copilot.tools):
        logger.warning(
            "backend/copilot/tools.py holds the demo's arrange_nodes tool. "
            "It's for the demo only: take it out with `git restore backend/copilot/tools.py`."
        )
    main()
