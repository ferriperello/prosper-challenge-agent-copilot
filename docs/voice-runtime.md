# Voice runtime

How a test call runs, from the browser to the bot. The runtime is Pipecat's development runner (`pipecat.runner.run`), started by `main()` at the bottom of `backend/bot.py`.

## The server

- **One FastAPI app.** `pipecat.runner.run` exposes a module-level `app`. Routes added to it before `main()` is called are served next to the runner's own routes.
- **One process.** The runner starts uvicorn with a single process, and each call's bot runs as a background task inside it. A slow request handler therefore delays real-time audio for every live call.
- **CORS** allows all origins by default.
- **Prebuilt client** at `/client`: Pipecat's own test page. It posts straight to `/api/offer` and sends no data of ours.

## Starting a call

1. The client calls `POST /start` with `{"transport": "webrtc", "body": {...}}`. The runner keeps `body` in memory for that session and returns a `sessionId`.
2. The client sends its WebRTC offer to `/sessions/{sessionId}/api/offer`. The runner looks up the stored `body`.
3. The runner calls `bot(runner_args)` in `backend/bot.py`, where `runner_args.body` is the `body` from step 1.

Any JSON can travel in `body`. It's the way to tell the bot what to run.

## Which agent a call runs

`choose_agent` in `backend/runtime/choice.py` reads the agent from `runner_args.body`:

| Body | Runs |
|---|---|
| `{"agent_id": "scheduler", "target": "draft"}` | the agent's draft, as autosaved |
| `{"agent_id": "scheduler", "target": "latest"}` | the agent's highest saved version |
| none | the `scheduler` agent's latest version |

The prebuilt `/client` sends no body, so it always runs the scheduler.

## The agent's side of a call: `CallCore`

`CallCore` in `backend/runtime/call_core.py` builds what every call runs around the agent: the `CallRecorder`, the `AgentBuilder` (with the recorder's wrapped tools), the OpenAI LLM service on the agent's model, the `LLMContext` with its aggregator pair, and the `FlowManager` once the caller has a worker. `bot.py` puts audio around it; text calls ([scenarios.md](scenarios.md)) put a turn tracker around it.

- **Change the agent's wiring here, not in `bot.py`.** A text call that passes must predict a voice call, so both use this one core.
- **The model is set with `settings=OpenAILLMService.Settings(model=...)`.** Passing `model=` directly is deprecated in Pipecat 1.4.
- **`core.start(flow_manager)` enters the initial node.** Call it once the pipeline runs: on `on_client_connected` for a voice call, on `on_pipeline_started` for a text call.

- **"latest" needs a saved version.** A new agent has only a draft, and `choose_agent` raises `UnknownVersionError` for it. The call then never speaks, as described below. Offer "latest" only for agents with versions.
- **An unknown id** raises `UnknownAgentError`, with the same effect.

## Failures

- **An agent error after connecting is silent for the caller.** The bot builds the agent after the WebRTC connection exists, inside a background task. If building fails, the browser sees a connected call that never speaks. Validate an agent before starting a call with it.

## The editor's call panel

The editor places test calls from `frontend/src/app/call/`, with `@pipecat-ai/client-js`, `@pipecat-ai/client-react` and `@pipecat-ai/small-webrtc-transport`.

- **One client while the panel is open.** `CallProvider` creates a `PipecatClient` over `SmallWebRTCTransport`, with the microphone on and no camera, when the panel opens, and drops it when the panel closes, which ends the call. The client throws in a browser without WebRTC, so the panel then shows a warning instead.
- **Starting:** `useTestCall` calls `startBotAndConnect({endpoint: <api>/start, requestData: {transport: "webrtc", body: {agent_id, target}}})`. The transport sends its offer to the session URL built from the `sessionId` that `/start` answers.
- **A call on the draft is checked first.** `DraftSync.readyForCall()` sends the pending draft, validates what was sent, and marks its errors; with any error, no call starts. A call on `latest` starts at once: a version can't be saved with errors.
- **`node_changed`** sets the editor store's `activeNode`, which highlights its card. A disconnect, or leaving the editor, clears it.
- **The transcript** is `usePipecatConversation().messages`: the caller's and the agent's turns, and each function call, with its name, arguments and result. It scrolls to the newest line as it grows.
- **Typed turns:** while a call is live, the input under the transcript sends text with `usePipecatConversation().sendText`, for testing without a microphone. RTVI's `send-text` handler, on by default, appends it to the LLM context as the caller's turn and runs the LLM at once, so the agent answers out loud. A typed turn lands in the call record's transcript like a spoken one.
- **The canvas is read-only while a call runs,** from the check until the call ends, because the bot loaded its graph at the start and won't follow edits.

## Talking to the browser during a call

- **RTVI is on by default.** `PipelineWorker` adds an RTVI processor and observer to every pipeline, and exposes the processor as `worker.rtvi`.
- **Transcripts come for free.** The RTVI observer sends the user's transcriptions and the bot's output to the client.
- **Function calls are reported in full.** By default RTVI sends only a function call's id. `bot.py` sets `function_call_report_level={"*": FULL}`, so every function call, tool or edge, reaches the browser with its name, arguments and result. Only the editor's test calls use RTVI; a production setup facing real callers would choose a level per function, or none.
- **Custom messages:** `worker.rtvi.send_server_message(data)` sends any JSON to the client, which receives it as a server message in `@pipecat-ai/client-js` and `@pipecat-ai/client-react`.
- **Node changes:** the bot sends `{"type": "node_changed", "node": "<node name>"}` on every transition, and sends the current node again when the client reports ready (RTVI's `on_client_ready`). The builder awaits its `on_node` callback in each edge handler, before Pipecat Flows moves the call to the target, so the message arrives while the LLM's function call is being handled, before the new node's first reply.
- **Messages sent before the client is ready can be lost.** The initial node is entered on `on_client_connected`, when the WebRTC connection exists but the browser may not have opened its data channel yet, so that first message may never arrive. Sending the current node on `on_client_ready` covers it.

## The call record

When a voice call ends, `bot.py` writes one record with `CallLog` ([storage.md](storage.md)) at `backend/data/agents/<agent id>/calls/<call id>.json`. The record is written after `runner.run()` returns, which happens both when the caller hangs up and when an end node ends the call. `CallRecorder` in `backend/runtime/recorder.py` builds it:

| Field | Holds |
|---|---|
| `id` | the call id, which sorts by time |
| `source` | `"generated"` for the seeded calls made by a script ([calls.md](calls.md)); absent for real calls |
| `agent_id`, `target` | what ran: `"draft"`, `"latest"`, or `"proposal"` (a Copilot proposal, in its scenario runs) |
| `version` | the version number, when `target` is `"latest"` |
| `graph` | a copy of the graph that ran, when `target` is `"draft"` or `"proposal"`: those change, versions don't |
| `started_at`, `ended_at` | UTC times, ISO 8601 |
| `ended_by` | `"agent"` (an end node finished it), `"caller"` (the caller hung up) or `"turn_limit"` (a text call that never ended by itself). A voice call is `"agent"` when it stopped in an end node. Records written before this field have no `ended_by`. |
| `nodes` | the node names visited, in order, starting with the initial node |
| `tool_calls` | `[{tool, args, result}]`, in order |
| `transcript` | the call in order: `{role, text}` for speech, with `role` being `"user"` or `"assistant"`, and `{role: "function_call", function, args, result}` for each function the agent called, a tool or a move to another node. `result` is `null` when the call ended before the function answered. |

- **Tools are recorded by wrapping them.** `CallRecorder.wrap_tools` copies each tool with a `run` that notes the arguments and the result. The copies call the same functions, so they still share one calendar.
- **A text call's record has the same shape**, so everything that reads calls reads both.
- **The transcript holds speech and function calls, in order.** It comes from the `LLMContext` messages at the end of the call; node prompts are left out. The bot's turns are what was spoken, cut short when the caller interrupted. The order is what makes it useful: it shows when the agent said "booked" against when `book_slot` answered.
- ***Pipecat runs functions as async tasks.*** The `tool` message after a function call only says `{"type": "async_tool", "status": "running"}`; the result comes later as a `developer` message, `{"type": "async_tool", "status": "finished", "tool_call_id", "result"}`, with `result` a JSON string. `transcript()` matches results to calls by `tool_call_id`, and also takes a plain `tool` message's content as the result.
- **`tool_calls` stays**: the scenario checks read it, and it lists tools only, without node moves.
- **`CallRecord` in `backend/runtime/record.py`** describes a record as pydantic models, so a route can return one and the generated client types it. The recorder still writes plain dicts.
- **Fields are only added, never changed,** so old records stay readable. Records written before function calls joined the transcript hold only speech there.

## Pipecat Flows functions

- A function handler returns `(result, next_node)`. With a node, the call moves there. With `None`, the LLM receives `result` and the call stays in the current node.
- `FlowManager(global_functions=...)` makes functions available in every node.
