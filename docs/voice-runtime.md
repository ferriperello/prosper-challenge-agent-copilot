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

- **"latest" needs a saved version.** A new agent has only a draft, and `choose_agent` raises `UnknownVersionError` for it. The call then never speaks, as described below. Offer "latest" only for agents with versions.
- **An unknown id** raises `UnknownAgentError`, with the same effect.

## Failures

- **An agent error after connecting is silent for the caller.** The bot builds the agent after the WebRTC connection exists, inside a background task. If building fails, the browser sees a connected call that never speaks. Validate an agent before starting a call with it.

## Talking to the browser during a call

- **RTVI is on by default.** `PipelineWorker` adds an RTVI processor and observer to every pipeline, and exposes the processor as `worker.rtvi`.
- **Transcripts come for free.** The RTVI observer sends the user's transcriptions and the bot's output to the client.
- **Custom messages:** `worker.rtvi.send_server_message(data)` sends any JSON to the client, which receives it as a server message in `@pipecat-ai/client-js` and `@pipecat-ai/client-react`.
- **Node changes:** the bot sends `{"type": "node_changed", "node": "<node name>"}` once for the initial node when the client connects, then on every transition. The builder awaits its `on_node` callback in each edge handler, before Pipecat Flows moves the call to the target, so the message arrives while the LLM's function call is being handled, before the new node's first reply.

## The call record

When a call ends, `bot.py` writes one record with `CallLog` ([storage.md](storage.md)) at `backend/data/agents/<agent id>/calls/<call id>.json`. The record is written after `runner.run()` returns, which happens both when the caller hangs up and when an end node ends the call. `CallRecorder` in `backend/runtime/recorder.py` builds it:

| Field | Holds |
|---|---|
| `id` | the call id, which sorts by time |
| `agent_id`, `target` | what ran: `"draft"` or `"latest"` |
| `version` | the version number, when `target` is `"latest"` |
| `graph` | a copy of the draft that ran, when `target` is `"draft"`: drafts change, versions don't |
| `started_at`, `ended_at` | UTC times, ISO 8601 |
| `nodes` | the node names visited, in order, starting with the initial node |
| `tool_calls` | `[{tool, args, result}]`, in order |
| `transcript` | `[{role, text}]`, with `role` being `"user"` or `"assistant"` |

- **Tools are recorded by wrapping them.** `CallRecorder.wrap_tools` copies each tool with a `run` that notes the arguments and the result. The copies call the same functions, so they still share one calendar.
- **The transcript holds only spoken text.** It comes from the `LLMContext` messages at the end of the call. Node prompts, function calls and their results are left out, since `nodes` and `tool_calls` cover them. The bot's turns are what was spoken, cut short when the caller interrupted.
- **Fields are only added, never changed,** so old records stay readable.

## Pipecat Flows functions

- A function handler returns `(result, next_node)`. With a node, the call moves there. With `None`, the LLM receives `result` and the call stays in the current node.
- `FlowManager(global_functions=...)` makes functions available in every node.
