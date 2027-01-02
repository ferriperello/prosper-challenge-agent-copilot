# Prosper Challenge — Agent Copilot

How it's built, and why: [solution.md](solution.md).

Voice AI for healthcare scheduling. An agent is a **graph of nodes** (Pipecat Flows), defined declaratively as JSON and compiled into a runnable voice pipeline.

- **Phase 1** — a UI to edit the node graph and place a test call.
- **Phase 2** — an Agent Copilot, docked in the editor, that builds agents from written guidelines and fixes them from production calls and flagged issues. It changes a copy of the agent and proves each change with scenarios (simulated text calls) before you accept it.

A walk-through of both, with the exact messages to type: [docs/demo/demo-script.md](docs/demo/demo-script.md).

```
browser mic  ->  ElevenLabs STT  ->  OpenAI LLM  ->  ElevenLabs TTS  ->  browser
```

The editor is a React app in `frontend/`. Pipecat's dev runner also ships a **prebuilt browser client** at `/client`, for a quick test call without the editor.

## Quickstart

Requires **Python 3.11+** with [**uv**](https://docs.astral.sh/uv/getting-started/installation/) (uv fetches a matching Python if needed), and **Node.js 20.19+ or 22.12+** with npm. From the repo root:

```bash
cp backend/.env.example backend/.env   # then fill in OPENAI_API_KEY and ELEVENLABS_API_KEY
make install            # uv sync: creates backend/.venv from uv.lock
make frontend-install   # npm ci in frontend/
make dev                # backend on :7860 and the editor on http://localhost:5173; Ctrl+C stops both
```

Open http://localhost:5173 and pick an agent. `make help` lists all targets.

The Copilot runs on `gpt-5.5` by default, and scenario runs on `gpt-5.4` (the simulated caller) and `gpt-5.4-mini` (the judge). If your key can't use one of them, set `COPILOT_MODEL`, `CALLER_MODEL` or `JUDGE_MODEL` in `backend/.env`; otherwise the Copilot's chat shows "The round failed:" with OpenAI's error. Values in `backend/.env` win over variables exported in your shell, so a key exported for other work is never used here by mistake.

**Without the editor:** `make run` starts the backend alone. Its URL, `http://localhost:7860/client`, is Pipecat's prebuilt browser client: click **Connect**, allow the microphone, and talk to the `scheduler` agent's latest version.

Agents, calls, scenarios, flagged issues and Copilot conversations live in `backend/data/`, which git ignores. On its first start, the backend fills it from the committed `backend/seed/`, so you begin with two demo agents: **Demo1 Scheduler** (id `scheduler`), with its production calls and flagged issues, and **Demo2 Arrange** (id `arrange`), a small agent with its cards scattered on the canvas. To start over, or to pick up seeds added later, stop the backend, delete `backend/data/`, and start it again.

`make test` runs the backend and frontend tests; it needs no API keys. `make test-live` runs the backend tests that make real OpenAI calls; they take minutes and cost money, so `make test` leaves them out. After changing a backend route, run `make client` while the backend runs, to regenerate the editor's API client.

Prefer raw `uv`? The same commands without `make`:

```bash
uv sync --directory backend            # install dependencies
uv run --directory backend python bot.py   # run the agent
```

## Layout

| Path | Responsibility |
| --- | --- |
| `backend/bot.py` | The voice pipeline (WebRTC + ElevenLabs STT/TTS + OpenAI LLM). Loads the agent the call names from `backend/data/` via `AgentBuilder`, runs it, and records the call. No graph logic lives here. |
| `backend/agent_builder/` | All agent-building code. `schema.py` = the declarative `AgentConfig` / `Node` / `Edge` contract; `builder.py` = `AgentBuilder`, which loads + validates the JSON and compiles it into a Pipecat Flows graph. |
| `backend/api/` | The editor's HTTP routes, served by the same process as the voice agent. See `docs/api.md`. |
| `backend/storage/` | Agents, drafts, versions, layouts, call records, scenarios, runs, flagged issues and Copilot conversations as JSON files, and the startup seed. See `docs/storage.md`. |
| `backend/tools/` | The tools an agent can call, over an in-memory calendar: check availability, book, find and cancel a booking. See `docs/tools.md`. |
| `backend/runtime/` | What a call needs around the agent: which stored graph to run, the call record, and text calls on the same runtime. |
| `backend/scenarios/` | Scenario tests: a simulated caller, checks and a judge, run as text calls. See `docs/scenarios.md`. |
| `backend/calls/` | Production data for the Copilot: the funnel, flagged issues, and redaction. See `docs/calls.md`. |
| `backend/copilot/` | The Agent Copilot: its loop, tools, prompt, proposals and live feed. See `docs/copilot.md`. |
| `frontend/` | The editor: React, MUI, TanStack Router and Query, and an API client generated from the backend's OpenAPI description. |
| `backend/data/` | Agents (draft, saved versions, canvas layout), calls, scenarios and their runs, flagged issues and Copilot conversations, as JSON files. Ignored by git; filled from `backend/seed/` when it holds no agents. |
| `backend/seed/` | The committed seed, in the data folder's layout: the `scheduler` agent ("Demo1 Scheduler") with its scenarios, generated production calls and flagged issues, and `arrange`, with a scattered layout for the demo. |
| `backend/example_flow.json` | The example agent **as data** — a clinic scheduler: the format the Copilot reads and edits. |
| `docs/demo/` | The demo script, and the tool a developer pastes into the backend during it. |

A call runs the agent its start body names, `{"agent_id": ..., "target": "draft" | "latest"}`. Pipecat's `/client` page sends none, so it runs the `scheduler` agent's latest version. See `docs/voice-runtime.md`.