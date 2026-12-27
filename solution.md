# Solution

How to run it is in [README.md](README.md). This document covers what was built and why.

## Phase 1 — The agent builder

### Overview

A deployment engineer opens an agent, edits its graph on a canvas, and places a test call from the same screen. While the call runs, the canvas follows the conversation.

- **The agents list** creates an agent. A new one starts with a single node that greets the caller and ends the call, so it can be called right away.
- **The editor** shows the agent as a left-to-right graph:
  - one card per node, plus Start and End markers;
  - one arrow per transition, labelled with the function that takes it.
  - Clicking a card or an arrow opens it in a side panel: the node's prompts and tools, or the transition's function, condition, parameters and target. With nothing selected, it shows the agent's own settings: name, persona, voice and model.
- **Every change is kept.** The editor autosaves a draft and validates the graph as you type. An issues strip under the canvas lists every error and warning, and clicking one selects the node or transition at fault.
- **Save version** freezes the draft as a numbered, immutable version. It is refused while the draft has errors, and the cards and arrows at fault are marked red.
- **Test call** opens a call panel in place of the side panel:
  - it runs either the draft or the latest saved version;
  - the active node glows green and the canvas pans to it;
  - the live transcript shows every turn, including each tool call with its arguments and result;
  - with no microphone, you can type a turn.
  - The graph is read-only while the call runs.
- **Every call is recorded** on the server: the agent and version it ran, the nodes it passed through, the transcript and the tool calls. That record is the raw material for Phase 2.

```
browser (React editor)                      backend (one Python process)
 ├─ canvas, side panel, issues   ── HTTP ──▶  editor API   ──▶  JSON storage
 └─ call panel                   ── WebRTC ─▶ voice bot    ──▶  same storage
        ▲                                      │  STT → LLM → TTS
        └──────── RTVI: transcript, tool calls, node changes
```

### Key decisions

| Decision | Choice | Why |
|---|---|---|
| Canvas framework | React, TypeScript and Vite, with React Flow | The shortest path to a node editor, and Pipecat's own React SDK provides the call hooks. |
| Test call | Our own call panel on `@pipecat-ai/client-react` and the SmallWebRTC transport | The prebuilt client can't choose which agent to call. Our own panel can, and it can light up the active node as you talk. |
| What a call runs | The call names a stored agent and a target, draft or latest version. The bot loads that graph from storage. | Phase 2 needs stored, versioned agents anyway. Autosave removes "save before you test", and versions stay deliberate releases. |
| Storage | JSON files behind two small classes, one for agents and one for call records. Every write is atomic: write a temp file, then rename. | No dependency and no schema code at demo scale. Agents and calls stay readable in the repo. |
| Seed data | A committed, read-only seed folder. The live data folder is ignored by git and filled from the seed when empty. Tests build their own data. | The app never writes into tracked files, and tests don't break when someone edits an agent in the UI. |
| Node positions | Auto-layout (dagre) for nodes with no position. Dragged positions are stored in a layout file, outside the versioned graph. | Moving a card isn't a change to the agent, so it never creates a version difference. Nodes added without a position, for example by the Copilot, are placed automatically. |
| Validation | One validator in Python. It returns every issue, with its severity and the node or transition at fault. Errors block Save and calls; warnings block nothing. | One rule set serves the editor, Save, the bot and the Phase 2 Copilot, and it can't drift from the runtime. A list of located issues is to the Copilot what compiler errors are to a coding agent. |
| When issues show | The issues strip is always current. The canvas stays clean while you edit, and marks appear only when Save or a call is refused. A mark clears as soon as its issue is gone. | You can be mid-edit without a canvas full of red. When it matters, the fault is pointed at. |
| Editor state | A Zustand store holds the graph in the backend's agent format. React Flow's nodes and edges are derived from it. TanStack Query holds server data. | The agent format is what the validator, the bot and the Copilot use, so it is the editor's truth too. A Copilot edit becomes a single replace of the graph. |
| UI stack | MUI, file-based TanStack Router, TanStack Query, and an API client generated from FastAPI's OpenAPI description | A familiar stack is the fastest path. The generated client removes a class of bugs where the UI and the Python routes disagree. |
| Tools | A small catalog of tools that run without leaving the node: `check_availability` and `book_slot`, over an in-memory calendar. A node lists the tools it may use by name. | Scheduling is the main use case, so Phase 2 will use both. Tools are built by engineers and chosen per node, so neither the user nor the Copilot can invent one that doesn't exist. |
| Docker | Not used for development. Production is described below. | WebRTC media over UDP inside containers on macOS would put the live demo at risk. |

### Live node tracking

The bot sends a `node_changed` server message over RTVI on every transition. It sends the current node again when the client reports it is ready, because a message sent before then can be lost. The editor stores the active node and highlights it.

Tool calls are reported with their arguments and results, so the transcript shows what the agent did, not only what it said.

### Does validation scale?

The editor validates on every change, so the question comes up:
- **The check is pure.** A graph goes in and issues come out, with no storage or LLM. It takes well under a millisecond at 5–50 nodes and holds no state, so any instance can answer it, behind a load balancer.
- **It runs only on change**, debounced. An idle editor sends nothing.
- **It costs less than autosave**, which also writes.

Three changes for production:
1. **Split the editor API from the voice workers.** Today the Pipecat runner serves the editor's routes and runs every bot in one process and one event loop, so a burst of API requests competes with real-time audio. In production they are separate services that scale on their own (see Deployment).
2. **Keep fast and slow checks apart.** Structural checks stay on the live loop. Heavier checks, such as an LLM reviewing prompts, run on Save or in the background, and report into the same issues list.
3. **Usual API hygiene:** authentication, per-user rate limits, and a maximum graph size.

Validating in the browser instead was rejected for two reasons:
- porting the rules to TypeScript means two copies that drift apart;
- running the Python in the browser (Pyodide) costs about 10 MB.

### Demo trade-offs

| Demo choice | Why, for the demo | Production answer |
|---|---|---|
| Agent ids are slugs of the name (`scheduler`, `prosper-scheduler-2`) | Readable folders and URLs | UUIDs: they never collide, and never mislead after a rename |
| Storage is JSON files on disk | No dependency, no schema code, readable in the repo | A database, with transactions and queries over calls |
| The editor API and the voice bots share one process | The Pipecat runner already serves both | Separate services, so API load never competes with real-time audio |
| No authentication, rate limits or graph size limit | One local user | All three, on every route |
| One editor at a time, no conflict handling between tabs | One local user | Version checks on save, or live collaborative editing |
| The calendar is in memory, shared by all calls, and reset on restart | Bookings stay visible across calls with no real system | The clinic's scheduling system, behind the same tools |
| Only two tools, from a fixed catalog | Scheduling is the main use case, and the scope stays small | A catalog of integrations built by engineers |
| Tool arguments and results are sent to the browser in full | The transcript shows what the agent did | Report only to authorised editor sessions, and redact patient data per tool |
| Docker isn't part of the run steps | WebRTC over UDP inside containers on macOS risks the live demo | Containers, as below |

### Out of scope

Each item is a deliberate cut:
- **Tools:** only `check_availability` and `book_slot`. Global tools, available in every node, aren't supported.
- **Versions:** no browsing, comparing or restoring old versions. A call runs the draft or the latest saved version, nothing older.
- **Users:** no authentication, no multiple users, no handling of conflicting edits from several tabs.
- **One process:** the editor API isn't split from the voice workers.
- **Text-only calls:** there is no simulator that runs a call without audio. Typed turns go through a real voice call.
- **Docker** for development.

### Deployment

In production, everything ships as containers, the way Pipecat Cloud deploys bots:
- **The editor** is static files behind a CDN.
- **The editor API** is a stateless HTTP service: agents, drafts, versions, validation and call records. It scales on request load, over a database.
- **The voice workers** are a separate pool. Each call runs in a worker that loads the agent version it names. The pool scales on concurrent calls, not on API traffic. A small session service answers `/start`, picks a worker, and hands back where to connect, as the dev runner does today in one process.

**WebRTC media is UDP**, and that's what the deployment has to plan for:
- each worker either exposes a UDP port range with a public address,
- or, more often, media goes through a TURN server, which also gets through restrictive networks.
