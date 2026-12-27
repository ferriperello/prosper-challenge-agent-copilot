# Agent guide

Voice AI for healthcare scheduling. An agent is a graph of nodes (Pipecat Flows), defined as JSON and compiled into a runnable voice pipeline: browser microphone, ElevenLabs speech-to-text, OpenAI LLM, ElevenLabs text-to-speech, back to the browser.

## Run

From the repo root, with Python 3.11+ and `uv`:

```bash
make install   # create backend/.venv from uv.lock
make run       # start the voice agent, then open http://localhost:7860/client
```

Secrets go in `backend/.env` (copy `backend/.env.example`).

## Layout

| Path | Responsibility |
|---|---|
| `backend/bot.py` | The voice pipeline. Loads the agent a call names through `AgentBuilder`, runs it, sends node changes, records the call. No graph logic. |
| `backend/agent_builder/schema.py` | The agent format: `AgentConfig`, `Node`, `Edge`. |
| `backend/agent_builder/builder.py` | `AgentBuilder`: loads and validates an agent, and compiles it into Pipecat Flows nodes. |
| `backend/agent_builder/validation.py` | `validate`: every issue in an agent, as errors and warnings. |
| `backend/agent_builder/tool.py` | `Tool`: a function the LLM calls without leaving the node. |
| `backend/tools/` | The tool catalog: scheduling tools over an in-memory calendar. |
| `backend/runtime/` | Per call: `choose_agent` (which stored graph runs) and `CallRecorder` (the call record). |
| `backend/api/` | The editor's HTTP routes, added to the runner's app by `bot.py`. |
| `backend/storage/` | `AgentStore` (drafts, versions, layout) and `CallLog` (call records), as JSON files. |
| `backend/data/` | The stored agents and their calls. The `scheduler` agent is seeded. |
| `backend/tests/` | pytest tests. Run `uv run pytest` in `backend/`. |
| `backend/example_flow.json` | An example agent: a clinic scheduler. |

## Docs

Read the doc that matches the work before changing that area.

| Doc | Read it when you |
|---|---|
| [docs/api.md](docs/api.md) | add or change an editor route, or a request or response body |
| [docs/agent-format.md](docs/agent-format.md) | change the agent JSON format, write an agent, or change how it is compiled |
| [docs/storage.md](docs/storage.md) | read or write agents, versions, layouts or call records |
| [docs/tools.md](docs/tools.md) | add or change a tool, or change how tools reach the builder |
| [docs/voice-runtime.md](docs/voice-runtime.md) | change how a call starts, which agent it runs, what the bot sends to the browser, or what a call record holds |

When a change adds a lasting fact that the code doesn't show quickly (a convention, an invariant, a flow, a trap), add it to the matching doc, or add a doc and a row above.
