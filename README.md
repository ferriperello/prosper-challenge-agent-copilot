# Prosper Challenge — Agent Composer

How it's built, and why: [solution.md](solution.md).

Voice AI for healthcare scheduling. An agent is a **graph of nodes** (Pipecat Flows), defined declaratively as JSON and compiled into a runnable voice pipeline.

- **Phase 1** — a UI to edit the node graph and place a test call.
- **Phase 2** — an AI Composer that generates and iterates on agents from natural language.

```
browser mic  ->  ElevenLabs STT  ->  OpenAI LLM  ->  ElevenLabs TTS  ->  browser
```

The editor is a React app in `frontend/`. Pipecat's dev runner also ships a **prebuilt browser client** at `/client`, for a quick test call without the editor.

## Quickstart

Requires **Python 3.11+** and [**uv**](https://docs.astral.sh/uv/getting-started/installation/) (uv will fetch a matching Python for you if needed). First copy `backend/.env.example` to `backend/.env` and fill in `OPENAI_API_KEY` and `ELEVENLABS_API_KEY`. Then, from the repo root:

```bash
make install   # uv sync — creates backend/.venv and installs from uv.lock
make run       # uv run python bot.py
```

Open the URL it prints (default `http://localhost:7860/client`), click **Connect**, allow mic access, and talk to the agent. `Ctrl+C` to stop. (`make help` lists all targets.)

### The editor

Also requires **Node.js** with npm.

```bash
make frontend-install   # npm ci in frontend/
make dev                # backend on :7860 and editor on http://localhost:5173; Ctrl+C stops both
```

Agents and call records live in `backend/data/`, which git ignores. On its first start, the backend fills it from the committed `backend/seed/`, so you begin with the `scheduler` agent. To start over, or to pick up seeds added later, stop the backend, delete `backend/data/`, and start it again.

`make test` runs the backend and frontend tests. `make test-live` runs the backend tests that make real OpenAI calls; they cost money, so `make test` leaves them out. After changing a backend route, run `make client` while the backend runs, to regenerate the editor's API client.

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
| `backend/storage/` | Agents, drafts, versions, layouts and call records as JSON files, and the startup seed. See `docs/storage.md`. |
| `backend/tools/` | The tools an agent can call: checking availability and booking a slot on an in-memory calendar. See `docs/tools.md`. |
| `backend/runtime/` | What a call needs around the agent: which stored graph to run, and the call record. |
| `frontend/` | The editor: React, MUI, TanStack Router and Query, and an API client generated from the backend's OpenAPI description. |
| `backend/data/` | Stored agents (draft, saved versions, canvas layout) and their call records, as JSON files. Ignored by git; filled from `backend/seed/` when it holds no agents. |
| `backend/seed/` | The committed seed: the `scheduler` agent, in the data folder's layout. |
| `backend/example_flow.json` | The example agent **as data** — a clinic scheduler. The artifact the Phase 2 Composer generates/edits. |

A call runs the agent its start body names, `{"agent_id": ..., "target": "draft" | "latest"}`. Pipecat's `/client` page sends none, so it runs the `scheduler` agent's latest version. See `docs/voice-runtime.md`.