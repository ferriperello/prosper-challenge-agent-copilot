# Agent guide

Voice AI for healthcare scheduling. An agent is a graph of nodes (Pipecat Flows), defined as JSON and compiled into a runnable voice pipeline: browser microphone, ElevenLabs speech-to-text, OpenAI LLM, ElevenLabs text-to-speech, back to the browser.

## Run

From the repo root, with Python 3.11+ and `uv`, and Node.js 20.19+ or 22.12+ with npm for the editor:

```bash
make install            # create backend/.venv from uv.lock
make run                # start the voice agent, then open http://localhost:7860/client
make frontend-install   # install the editor's packages from frontend/package-lock.json
make dev                # backend and editor together; the editor is at http://localhost:5173
make test               # backend and frontend tests
make test-live          # backend tests that call OpenAI: cost money, need backend/.env
make client             # regenerate frontend/src/client; the backend must be running
```

In `frontend/`: `npm run lint` checks lint and format with Biome, and `npm run format` fixes them.

Secrets go in `backend/.env` (copy `backend/.env.example`).

## Layout

| Path | Responsibility |
|---|---|
| `backend/bot.py` | The voice pipeline. Loads the agent a call names through `AgentBuilder`, runs it, sends node changes, records the call. No graph logic. |
| `backend/agent_builder/schema.py` | The agent format: `AgentConfig`, `Node`, `Edge`, the complete agent the builder compiles. |
| `backend/agent_builder/graph.py` | The agent as a draft: `AgentGraph`, `NodeModel`, `EdgeModel`, lenient pydantic models the editor's API and the Copilot share. |
| `backend/agent_builder/builder.py` | `AgentBuilder`: loads and validates an agent, and compiles it into Pipecat Flows nodes. |
| `backend/agent_builder/validation.py` | `validate`: every issue in an agent, as errors and warnings. |
| `backend/agent_builder/tool.py` | `Tool`: a function the LLM calls without leaving the node. |
| `backend/tools/` | The tool catalog: tools to book and cancel over an in-memory calendar. |
| `backend/runtime/` | Per call: `choose_agent` (which stored graph runs), `CallRecorder` (the call record) and `CallRecord` (its shape, for the API), `CallCore` (the agent's side of a call, shared by voice and text calls), and `run_text_call` (a call in text, on the same runtime). |
| `backend/scenarios/` | Scenario tests: the format, the simulated caller, the checks, the judge, `ScenarioRunner`, which places the text calls and scores them, and `ScenarioRuns`, which stores a set of scenarios as one run, for the Scenarios tab and the Copilot. |
| `backend/copilot/` | The Agent Copilot: rounds on the Responses API (`loop.py`), the tool registry (`tools.py`) and the tools in groups (`tool_groups.py`), conversations (`conversation.py`, `service.py`), the proposal, which owns its edits, renames and results (`proposal.py`), the live feed (`events.py`), the system prompt (`prompt.md`), edits by name (`edits.py`) and the diff with renames (`diff.py`). |
| `backend/calls/` | Production data beyond the raw records: the funnel, the flagged issue model, and redaction for what the Copilot reads. |
| `backend/api/` | The editor's HTTP routes, added to the runner's app by `bot.py`: agents and tools in `routes.py`, scenarios and runs in `scenario_routes.py`, calls, funnel and flagged issues in `call_routes.py`, the Copilot in `copilot_routes.py`. |
| `backend/storage/` | `AgentStore` (drafts, versions, layout), `CallLog` (call records), `ScenarioStore` (scenarios and runs), `FeedbackStore` (flagged issues) and `ConversationStore` (Copilot conversations), as JSON files, and `seed_if_empty`. |
| `backend/data/` | The live store: agents, their calls, scenarios, runs, flagged issues and Copilot conversations. Ignored by git; filled from `backend/seed/` at startup when it holds no agents. Tests never read it. |
| `backend/seed/` | The committed seed, in the data folder's layout: the `scheduler` agent (named "Demo1 Scheduler"), its scenarios, generated calls and flagged issues; and `arrange`, a small agent whose `layout.json` scatters its cards on purpose, for the demo. |
| `backend/scripts/` | Scripts run by hand: `generate_calls.py` makes the seeded calls from `personas.json`. |
| `frontend/src/routes/` | File-based TanStack Router routes. `src/routeTree.gen.ts` is generated from them by the Vite plugin. |
| `frontend/src/app/<feature>/` | One folder per feature: query hooks (`<feature>.client.ts`, where the feature has any), components, MSW handlers (`<feature>.mock.ts`), tests. |
| `frontend/src/app/agents/` | The agents list, the New agent dialog (with optional guidelines for the Copilot to build from), and the agent queries. |
| `frontend/src/app/editor/` | The editor: the Zustand store (the working copy of an agent), the React Flow canvas, the side panel, the calls overlay, and the sync that autosaves, validates and saves versions. |
| `frontend/src/app/call/` | The test call panel: the Pipecat client, starting a call, the live transcript, and the active node. |
| `frontend/src/app/scenarios/` | The Scenarios tab under the canvas (list, run, delete) and a scenario's result in the right column. |
| `frontend/src/app/copilot/` | The Copilot dock: the conversation query and send, the live round from the event stream, the chat with steps in words and scenario scores, and the floating button. |
| `frontend/src/app/proposal/` | Reviewing a Copilot proposal: the review graph the canvas draws, the Changes tab, before and after in the side panel, and Accept and Discard. |
| `frontend/src/app/calls/` | Production call data for the editor: the funnel query the calls overlay draws. |
| `frontend/src/client/` | Generated API client. Never edit it; run `make client`. |
| `frontend/src/tests/` | Test setup: `setup.ts` (the MSW server and jsdom stubs) and `render-app.tsx` (renders a route with the app's router and query client). |
| `frontend/src/shared-theme/` | The MUI theme. |
| `backend/tests/` | pytest tests. Run `uv run pytest` in `backend/`. |
| `backend/example_flow.json` | An example agent: a clinic scheduler. |
| `docs/demo/` | The demo script, and `arrange_nodes_tool.py`, the Copilot tool a developer pastes into `backend/copilot/tools.py` during the demo. Never commit it into `tools.py`; `backend/tests/test_demo_paste.py` checks the paste. |

## Docs

Read the doc that matches the work before changing that area.

| Doc | Read it when you |
|---|---|
| [docs/api.md](docs/api.md) | add or change an editor route, or a request or response body |
| [docs/agent-format.md](docs/agent-format.md) | change the agent JSON format, write an agent, or change how it is compiled |
| [docs/calls.md](docs/calls.md) | read calls, change the funnel, flagged issues or redaction, or generate the seeded calls again |
| [docs/copilot.md](docs/copilot.md) | change the Copilot: its loop, tools, prompt, conversations, proposal, live feed, edits or the graph diff |
| [docs/editor-state.md](docs/editor-state.md) | change the editor's store, canvas, side panel or strip, the Scenarios tab, the calls overlay, the Copilot dock, the proposal review, how the graph maps to React Flow, or how autosave, validation and marks work |
| [docs/scenarios.md](docs/scenarios.md) | write or run scenarios, change the caller, checks, judge or runs, run an agent in text, change how a bot turn or a text call ends, or write tests that call OpenAI |
| [docs/storage.md](docs/storage.md) | read or write agents, versions, layouts, call records, scenarios, runs, flagged issues or Copilot conversations |
| [docs/tools.md](docs/tools.md) | add or change a tool, change the calendar, or change how tools reach the builder |
| [docs/voice-runtime.md](docs/voice-runtime.md) | change `CallCore`, how a call starts, which agent it runs, what the bot sends to the browser, what a call record holds, or the editor's call panel |

When a change adds a lasting fact that the code doesn't show quickly (a convention, an invariant, a flow, a trap), add it to the matching doc, or add a doc and a row above.
