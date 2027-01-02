# Solution

This document covers what was built and why. [README.md](README.md) has the full run steps.

## Review it in 5 minutes

```bash
cp backend/.env.example backend/.env   # then fill in OPENAI_API_KEY and ELEVENLABS_API_KEY
make install && make frontend-install && make dev
```

Then:
1. Open http://localhost:5173 and pick **Demo1 Scheduler**.
2. Click **Show calls** on the canvas: 11 production calls reach `offer_times`, and only 5 reach `confirm`.
3. Open the Copilot with the floating button, bottom left, and send "What's wrong with the calls? Start with the biggest problem: reproduce it with a scenario, fix it, and propose. Leave the rest for later." (demo step 2). In a few minutes it proposes a fix, with scenario scores, as a diff on the canvas.

[docs/demo/demo-script.md](docs/demo/demo-script.md) is the full walk-through, with the exact messages to type.

**How reliable step 3 is.** Measured on 2027-01-02 with the default models (the Copilot on `gpt-5.5`): the message above, sent 5 times, each to a fresh copy of the seed. All 5 rounds reproduced the problem with a new scenario that failed on the draft, fixed it, and proposed it with scenario scores. 4 of the 5 made the one-sentence fix to `offer_times`, in 67 to 131 seconds, with every scenario passing but the cancel one, which fails on purpose. The fifth took 5 minutes and did more than asked: it also fixed the reschedule and cancel flaws, changing `offer_times` and adding 4 nodes, with every scenario passing.

### What you need

- **Python 3.11+** with uv, and **Node.js 20.19+ or 22.12+** with npm.
- **An OpenAI key and an ElevenLabs key.** ElevenLabs is needed for voice calls only.
- **Models:** the Copilot runs on `gpt-5.5`, the simulated caller of a scenario on `gpt-5.4`, and its judge on `gpt-5.4-mini`. Each model can be set in `backend/.env` (`COPILOT_MODEL`, `CALLER_MODEL`, `JUDGE_MODEL`). If your key can't use one of them, the first round fails, and the chat shows "The round failed:" followed by OpenAI's error; set `COPILOT_MODEL` to a model your key has.
- **Cost:** `make test` needs no keys and costs nothing. `make test-live` and the demo make real OpenAI calls. The full demo takes about 20 minutes, and each Copilot round costs from a few cents to a dollar.
- **For a voice call:** a current desktop browser with WebRTC, and a microphone. `localhost` counts as a secure origin, so the browser asks for the microphone with no HTTPS. With no microphone, type the caller's turns in the call panel.

One seeded scenario, "A caller who wants to cancel", fails on purpose: it shows a flaw that the demo leaves unfixed. The [problems table](docs/demo/demo-script.md#the-problems-in-demo1-scheduler) in the demo script lists it with the others.

### The challenge, requirement by requirement

| Requirement | Where it's met | Demo step |
|---|---|---|
| Edit an agent as a graph of nodes | The editor: the canvas, and the side panel for a card or an arrow | Any time: click a card and edit it |
| Create an agent | The agents list: **New agent**, empty or from a clinic's guidelines | 12 |
| Place a test call from the UI | **Test call**, top right: a voice call to the draft or the latest version, with the active node lit on the canvas | 4, 6 |
| A Copilot integrated in the UI | The Copilot dock, left of the canvas; its proposals show on the canvas as a diff | 2, 3 |
| Initial implementation from guidelines | **New agent** with guidelines: the Copilot builds the graph, writes a scenario per guideline, runs them and proposes | 12 |
| Production iteration from flagged issues | The Copilot reads the flagged issues, reproduces each with a failing scenario, fixes it and proposes | 5 |
| Detection from call data | **Show calls** paints the funnel on the canvas; the Copilot reads the funnel, then the calls it points at | 1, 2 |
| Mocked calls and flagged issues | The seed: 12 generated calls and 3 flagged issues for Demo1 Scheduler | [The problems](docs/demo/demo-script.md#the-problems-in-demo1-scheduler) |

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
| Storage | JSON files behind two small classes, one for agents and one for call records (Phase 2 adds scenarios, flagged issues and Copilot conversations). Every write is atomic: write a temp file, then rename. | No dependency and no schema code at demo scale. Agents and calls stay readable in the repo. |
| Seed data | A committed, read-only seed folder. The live data folder is ignored by git and filled from the seed when empty. Tests build their own data. | The app never writes into tracked files, and tests don't break when someone edits an agent in the UI. |
| Node positions | Auto-layout (dagre) for nodes with no position. Dragged positions are stored in a layout file, outside the versioned graph. | Moving a card isn't a change to the agent, so it never creates a version difference. Nodes added without a position, for example by the Copilot, are placed automatically. |
| Validation | One validator in Python. It returns every issue, with its severity and the node or transition at fault. Errors block Save and calls; warnings block nothing. | One rule set serves the editor, Save, the bot and the Phase 2 Copilot, and it can't drift from the runtime. A list of located issues is to the Copilot what compiler errors are to a coding agent. |
| When issues show | The issues strip is always current. The canvas stays clean while you edit, and marks appear only when Save or a call is refused. A mark clears as soon as its issue is gone. | You can be mid-edit without a canvas full of red. When it matters, the fault is pointed at. |
| Editor state | A Zustand store holds the graph in the backend's agent format. React Flow's nodes and edges are derived from it. TanStack Query holds server data. | The agent format is what the validator, the bot and the Copilot use, so it is the editor's truth too. A Copilot edit becomes a single replace of the graph. |
| UI stack | MUI, file-based TanStack Router, TanStack Query, and an API client generated from FastAPI's OpenAPI description | A familiar stack is the fastest path. The generated client removes a class of bugs where the UI and the Python routes disagree. |
| Tools | A small catalog of tools that run without leaving the node: `check_availability` and `book_slot`, over an in-memory calendar; Phase 2 adds `find_booking` and `cancel_booking`, for cancelling and rescheduling. A node lists the tools it may use by name. | Scheduling is the main use case, so the demo uses all four. Tools are built by engineers and chosen per node, so neither the user nor the Copilot can invent one that doesn't exist. |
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
| Agent ids are slugs of the name (`scheduler`, `scheduler-2`) | Readable folders and URLs | UUIDs: they never collide, and never mislead after a rename |
| Storage is JSON files on disk | No dependency, no schema code, readable in the repo | A database, with transactions and queries over calls |
| The editor API and the voice bots share one process | The Pipecat runner already serves both | Separate services, so API load never competes with real-time audio |
| No authentication, rate limits or graph size limit; the API accepts requests from any origin, Pipecat's runner default | One local user | All three, on every route, with requests accepted only from the editor's own origin |
| One editor at a time, no conflict handling between tabs | One local user | Version checks on save, or live collaborative editing |
| Autosave runs every 30 seconds; a reload, a closed tab, or a save that fails as you leave the editor loses the edits since the last save | Few requests, and leaving within the app sends what's pending | Save a second after the last edit, send what's pending as the tab closes, and warn before leaving with unsaved changes |
| No undo in the editor, and no way to restore a saved version; the Delete key removes a card without asking | Fewer moving parts; Save version keeps checkpoints to compare | An undo history in the store, and restoring any saved version as the draft |
| The calendar is in memory, shared by all calls, and reset on restart | Bookings stay visible across calls with no real system | The clinic's scheduling system, behind the same tools |
| Finding and cancelling a booking matches on the caller's name only | The seed has the clinic asking for a date of birth as a flagged issue, for the Copilot to handle | A second fact, such as the date of birth or phone number, checked by the tool before it shows or cancels a booking |
| Only two tools, from a fixed catalog (Phase 2 adds two more) | Scheduling is the main use case, and the scope stays small | A catalog of integrations built by engineers |
| Tool arguments and results are sent to the browser in full | The transcript shows what the agent did | Report only to authorised editor sessions, and redact patient data per tool |
| Docker isn't part of the run steps | WebRTC over UDP inside containers on macOS risks the live demo | Containers, as below |

### Out of scope

Each item is a deliberate cut:
- **Tools:** only `check_availability` and `book_slot` (Phase 2 adds `find_booking` and `cancel_booking`). Global tools, available in every node, aren't supported.
- **Versions:** no browsing, comparing or restoring old versions. A call runs the draft or the latest saved version, nothing older.
- **Users:** no authentication, no multiple users, no handling of conflicting edits from several tabs.
- **One process:** the editor API isn't split from the voice workers.
- **Text-only calls:** there is no simulator that runs a call without audio. Typed turns go through a real voice call. (Phase 2 adds text calls, for scenarios.)
- **Docker** for development.

### Deployment

In production, everything ships as containers, the way Pipecat Cloud deploys bots:
- **The editor** is static files behind a CDN.
- **The editor API** is a stateless HTTP service: agents, drafts, versions, validation and call records. It scales on request load, over a database.
- **The voice workers** are a separate pool. Each call runs in a worker that loads the agent version it names. The pool scales on concurrent calls, not on API traffic. A small session service answers `/start`, picks a worker, and hands back where to connect, as the dev runner does today in one process.

**WebRTC media is UDP**, and that's what the deployment has to plan for:
- each worker either exposes a UDP port range with a public address,
- or, more often, media goes through a TURN server, which also gets through restrictive networks.

## Phase 2 — The Agent Copilot

### The idea

Coding agents are trusted with real code for two reasons: **tests** tell them, and you, when a change works, and a **pull request** lets you read the change before it lands. Voice agents have neither, so today the deployment team finds out a change worked by phoning the agent, again and again.

The Copilot brings both to agents:
- **Scenarios are the agent's tests.** A scenario is a made-up caller with a goal, played by a model against the agent in a text call on the real runtime. Code checks what can be checked exactly (the node the call ended in, a tool's result), and a judge decides the rest, quoting the turn behind each verdict. A scenario runs 3 times and passes only at 3/3.
- **A proposal is the pull request.** The Copilot never edits your draft. It edits a copy, proves the change with scenarios, and proposes it. The canvas shows the proposal as a diff, and you accept or discard it.

It covers both of the team's jobs with one loop:
- **Production iteration.** "What's wrong with the calls?" The Copilot reads the funnel (where calls stop, which tool results fail), opens the calls the numbers point at, and reads the issues clients flagged. It reproduces the problem with a scenario that fails, fixes it with the smallest edit, runs every scenario on the proposal, and proposes the fix with its scores and the issues it addresses.
- **Initial implementation.** "New agent from guidelines": paste a clinic's brief, and the Copilot builds the graph, writes one scenario per guideline, runs them, fixes what fails, and proposes the agent.
- **Honest about tools.** The Copilot can't touch backend code, so it never invents a tool. When a guideline needs one the catalog lacks, it leaves that part out, says so, and ends with a short **For the developers** note the user can forward as is. The same goes for its own tools: asked to do something none of them does, it says so instead of faking it.

### What you see

- **The calls overlay** paints the production funnel on the canvas: how many calls reached each node and took each edge, and where they ended. The problem is visible before the Copilot says a word.
- **The Copilot dock**, on the left, collapses to a floating button. The chat shows each step in words as it happens ("Read the call funnel", "Ran scenarios on the draft"), each scenario's score under its step, with scores that open the run.
- **The review.** While a proposal waits, the canvas is locked and shows it: added cards and edges green, changed amber, removed red and faded, a renamed node as one change. A **Changes** tab lists each change in words; the side panel shows each changed field before and after, as a word diff. **Accept** and **Discard** sit across the top of the canvas.

### Where to find things

| What | Where |
|---|---|
| The agents, and a new agent from guidelines | The agents list: **New agent** |
| The agent's graph | The canvas, in the middle of the editor; click a card or an arrow to open it in the right column |
| Production calls, counted | **Show calls** on the canvas: calls per card and per arrow, and where calls ended |
| Production calls, one by one, and the flagged issues | No page of their own: the Copilot reads them and quotes them. Raw: `GET /agents/{id}/calls`, `/calls/{call id}` and `/feedback`, or `backend/data/agents/<id>/` |
| Validation errors and warnings | The **Issues** tab under the canvas |
| Scenarios and their runs | The **Scenarios** tab under the canvas; a run opens in the right column, with each call's transcript, checks and verdicts |
| The Copilot | The floating button, bottom left, opens the chat dock |
| A proposal | The canvas as a diff, the **Changes** tab, before and after in the right column, **Accept** and **Discard** across the canvas |
| Test calls and versions | **Test call** and **Save version**, top right |

The seeded agents, the problems in them, and a walk-through with the exact messages to type are in [docs/demo/demo-script.md](docs/demo/demo-script.md).

```
browser                                       backend (one Python process)
 ├─ chat ─── POST message ───────────────▶  round, a background task
 │                                            │  OpenAI Responses API, our own loop
 │   ◀──── server-sent events ──────────────  ├─ read:  funnel, calls (redacted), flagged issues
 ├─ canvas: proposal as a diff                ├─ edit:  the proposal, validated after each edit
 └─ Accept / Discard ────────────────────▶    ├─ test:  scenarios as text calls, same runtime as voice
                                              └─ propose
```

### Key decisions

| Decision | Choice | Why |
|---|---|---|
| What the Copilot is | A test-driven loop: evidence, a failing scenario, the smallest fix, every scenario green, then a proposal | It answers "how do you know the agent is right?", the real bottleneck once an agent exists, and the one thing a chat alone can't. It is the most direct translation of how coding agents work, and it serves both jobs. |
| How scenarios run | Text calls on the same runtime as voice calls: the same builder, LLM service, context and flow manager, without audio | Passing a scenario has to predict a real call, and only the real runtime gives that. With no audio to wait for, a booking call takes about ten seconds. Speech recognition errors are the one thing it skips. |
| How a scenario is judged | Exact checks where a fact decides it, an LLM judge for what's said, each verdict quoting a turn; 3 runs, passing at 3/3 | "The call ends in `confirm`" should be judged exactly. Most client complaints are about what's said, which needs a judge. The quoted turn makes a verdict checkable without reading every transcript. Three runs keep luck out of the green. |
| How the Copilot changes the graph | One tool per edit, addressed by name: `edit_text`, `update_node`, `add_edge`… Each answers with the validator's issues. `write_graph` only builds an agent from guidelines: one with no nodes, or only the starter `greeting`. | Small edits give a diff you can read and trust, as in a code review. The issues act as compiler errors: the Copilot fixes every error before it runs scenarios. |
| Where a change lands | A proposal apart from the draft, with Accept and Discard; the canvas is locked while a round runs or a proposal waits | It's the pull request: you accept a change with its proof next to it, not a stream of edits into your draft. Accept is refused if the draft changed since the proposal began, so your edits are never overwritten. |
| Renames in the diff | Renames are recorded as they apply, so a renamed node or edge shows as one change, and edges that only followed it show none | Otherwise a rename reads as a node removed and a new one added, with every edge into it changed. |
| The engine | Our own loop on OpenAI's Responses API, with `store=False`; the model's encrypted reasoning is kept in the conversation and sent back each step | The loop is short, and its steps are exactly what we store and stream; a framework would sit between us and them. OpenAI keeps no conversation state. |
| Models | The Copilot on `gpt-5.5`; the simulated caller on `gpt-5.4`, the judge on `gpt-5.4-mini`; each one a setting | The money goes to the Copilot's reasoning, not to the hundreds of caller turns a scenario run takes. The reviewers can run it with the keys they have. |
| The live feed | Server-sent events per round, resumed from the last event id | The live feel of a coding agent, words and edits as they happen, with no new dependency, and a reopened tab catches up by itself. |
| Conversations | Kept on the server, one current conversation per agent; a round runs as a background task | Close the tab mid-round and come back: the conversation, the running round and the proposal are there. |
| Detection | On demand, through the Copilot's tools; the funnel is plain counting, with no LLM, and the same function feeds the overlay | The funnel does the cheap, exact part (where calls stop), and the Copilot reads transcripts only where the numbers point. The overlay and the Copilot can never disagree. |
| Production data | Generated: made-up callers phoned the seeded agent through text calls, and three flagged issues were written against those calls | No real calls were given. Generated calls show the agent's real flaws, found the way a team would find them, not planted. |
| Patient data | What the Copilot reads of calls and flagged issues is redacted first: names become `[NAME_1]`, and phones, emails and dates of birth are hidden. Stored records keep everything. | The Copilot sends what it reads to OpenAI, and it needs the shape of a call, not who called. The clinic still needs the real name on a booking. |
| Tools the Copilot lacks | It says so and writes the **For the developers** note; a developer adds the tool in one place in the backend | The demo shows it live: asked to line up the cards on the canvas, the Copilot can't, a developer pastes the tool in (`docs/demo/arrange_nodes_tool.py`), and the next ask works. |

### Demo trade-offs

| Demo choice | Why, for the demo | Production answer |
|---|---|---|
| The canvas is locked during a Copilot round | No merge logic; a round lasts seconds to a few minutes | Let editing go on, and rebase the proposal on the new draft, or merge field by field |
| A round is a task in the server process; a restart stops it | The runner is one process already | A job queue with workers, so rounds survive restarts and scale apart from the API |
| One current conversation per agent; older ones stay on disk, with no list | Enough to close the tab and keep working | A conversation history per agent and per user |
| Detection runs when you ask the Copilot | The funnel makes it cheap; an inbox is a second product | Review each call when it's recorded, and collect findings in an inbox, grouped across calls |
| Production calls are generated | No real call data was given | Real calls, redacted before the Copilot reads them |
| Redaction is rules: function arguments that hold names, and patterns for phones, emails and dates of birth | No dependency, and it covers what the seeded calls hold | A local entity detector for names and health details said in passing, and a zero-retention agreement with the model provider |
| Scenarios pass at 3 of 3 runs | Keeps luck out at a cost of seconds and cents | More runs, and a pass rate tracked over time per scenario |
| Tests that call OpenAI run by hand (`make test-live`), not in `make test` | Offline tests stay fast and free; the live ones cost money and vary | In CI, as below |

### Taking it to production

The next steps, roughly in order:
1. **The live tests run in CI on deploy or on a schedule, not on every commit.** They take minutes, cost money and vary from run to run, so they get a budget, and a retry before a failure counts.
2. **An automatic reviewer.** Each call is reviewed when it's recorded, and the findings collect in an inbox, grouped across calls. Today detection waits for someone to ask.
3. **Rounds in a job queue**, with workers apart from the editor API and the voice workers, so a round survives a restart and a busy Copilot never competes with live audio.
4. **Accepted proposals reach callers through versions.** Accept changes the draft; a saved version, rolled out to a share of calls first, would show the fix in the funnel before every caller gets it.
5. **Scenario history.** Every run is kept already; a pass rate per scenario over time, and the agent's scenarios run on every saved version, turn them into a regression suite.
6. **Scenarios from real calls.** A flagged call becomes a scenario with one click: the caller's persona and goal taken from the transcript, redacted.
7. **Tool requests as tickets.** The **For the developers** notes go to the developers' queue, not through the user's copy and paste.
8. **Stronger redaction**, as in the trade-offs above, before real patient calls reach any model.
9. **Editing during a round**, with the proposal rebased on your changes, and a conversation history per user, with authentication.

### Monitoring

Today the backend can be followed only in part:
- **Logs** (loguru, to the console): a call starting, connecting and being recorded, each edge taken and each tool call with its arguments and result, a Copilot tool that fails, and a Scenarios tab run that fails.
- **Stored records** work as an audit trail: each call's transcript, nodes and tool calls, every scenario run, and every Copilot conversation with each step it took.
- **Pipecat's metrics are on** (time to first byte, token and character usage), but nothing collects them.

What's missing, for a monitoring system to build on:
1. **Structured logs**, as JSON, with the agent, version, call id, conversation and round on every line, so one call or one round can be followed end to end. Tool arguments get redacted in logs as they are for the Copilot; today they hold caller names. A failed Copilot round is logged, not only stored.
2. **Metrics**, exported with OpenTelemetry or Prometheus:
   - calls: how many, how long, how they ended, where they stop;
   - voice latency: speech-to-text, the LLM's time to first token, text-to-speech;
   - tools: calls and results per status, errors;
   - the Copilot: rounds, steps and time per round, tokens and cost, proposals accepted and discarded, tool failures;
   - scenarios: runs, pass rate, runs that error, OpenAI rate limits hit;
   - the API: requests, latency and errors per route.
3. **Traces:** one per call and one per Copilot round, with a span for each LLM call, tool call and scenario call, so a slow or failed step shows where the time went.
4. **Dashboards and alerts** on what would hurt first: failed or dropped calls, voice latency, daily OpenAI spend, rounds that fail, and scenario runs that error.

### Out of scope

Each item is a deliberate cut:
- **The automatic reviewer and its inbox.** Detection runs when you ask.
- **A list of past conversations.** Old ones stay on disk.
- **Editing while the Copilot works.** The canvas is locked during a round.
- **A page for call transcripts and flagged issues.** The canvas shows the calls counted, the Copilot reads the transcripts and issues, and the API serves them; a reader's page is the next screen to build.
- **A form to write scenarios by hand.** The Copilot writes and changes them; the Scenarios tab lists, runs and deletes them.
- **Providers other than OpenAI**, and agent frameworks.
- **Voice in scenarios:** speech recognition errors aren't tested.
- Still out from Phase 1: authentication, several users, restoring old versions, and a split between the editor API and the voice workers.
