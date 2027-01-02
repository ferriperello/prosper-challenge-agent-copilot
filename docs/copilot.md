# The Copilot

The Agent Copilot changes an agent the way a coding agent changes code: small, exact edits by name, each validated, on a copy of the agent apart from your draft, and reviewed as a diff with the scenarios that prove it. Its code is in `backend/copilot/`; its routes are in `backend/api/copilot_routes.py` ([api.md](api.md)).

## A round

You send a message; the Copilot answers it in a **round**, which runs as a background task (`CopilotService.send`), so closing the tab doesn't stop it. `run_round` (`copilot/loop.py`) is our own loop on the `openai` SDK's Responses API:

1. Send the instructions (`copilot/prompt.md`), the conversation's items, and the tool schemas.
2. Stream the response: text is published as it's written.
3. Run each function call it made through `CopilotTools.call`, and append the result.
4. Repeat until it answers without calling a tool.

- **`store=False`.** OpenAI keeps no conversation state between requests. The model's items (its encrypted reasoning, tool calls and results) are kept in the conversation's `items` and sent back on every step, with `include=["reasoning.encrypted_content"]`, so it reasons across the round. When a new round starts, tool results from earlier rounds longer than 2,000 characters (graph dumps, transcripts) are replaced by a short note that says to call the tool again; without that, every step would pay for them again, and a long conversation would outgrow the model's context. The current round's results stay whole. Everything the Copilot reads is still sent to OpenAI to be processed; what it reads of calls and flagged issues is redacted first ([calls.md](calls.md), "Redaction").
- **At most 60 tool steps** (`MAX_STEPS`). At the limit, one last request with `tool_choice="none"` asks for a summary of where it stopped.
- **A tool mistake is a result, not a crash.** An unknown tool, wrong arguments, a refused edit or an unknown id comes back as `{"error": ...}` for the Copilot to fix. Any other failure inside a tool, such as a storage error, comes back as `{"error": "The tool failed: ..."}` and is logged: OpenAI refuses a conversation with a tool call that has no output, so a missing output would break every later round. For the same reason, a round starts by answering any tool call an earlier, failed round left open. A failed model request ends the round with `status: "error"`.
- **The conversation is saved after every step**, so a reload shows the finished steps of a running round.
- **The model** is `COPILOT_MODEL` in `backend/.env`, `gpt-5.5` by default; it shares the OpenAI client with the scenario runner.

## Its tools

`CopilotTools` (`copilot/tools.py`) is the registry for one round: it holds every tool's JSON schema and handler, and runs a call by name. The tools themselves live in `copilot/tool_groups.py`, in four groups: `ReadTools`, `EditTools`, `ScenarioTools` and `ProposeTools`. Each group takes only what it uses: the narrow Protocols defined there (`Drafts`, `Calls`, `FlaggedIssues`, `Scenarios`), plus `ScenarioRuns` and the tool catalog where needed, and adds its tools with `register`. A developer adds a one-off tool in `CopilotTools.__init__` with `self._register(...)`; a set of tools gets its own group.

| Tool | Does |
|---|---|
| `get_graph` | The proposal's graph, or the draft's when there's no proposal, with its issues. |
| `list_tools` | The tool catalog, as `GET /tools` lists it. The Copilot can't add tools; when a fix needs one, it says so. |
| `call_stats` | The funnel over production calls ([calls.md](calls.md)). |
| `list_calls` | Production calls, newest first: nodes, how each ended, tools and statuses. No free text. |
| `read_call` | One call's transcript, redacted. |
| `list_feedback` | Flagged issues, redacted, with `addressed` when an accepted proposal fixed one. |
| the nine edits | The edits below ([Edits](#edits)), each a tool named by its `op`, on the proposal; each answers with the graph's issues. |
| `list_scenarios` | The agent's scenarios and the proposal's, with the proposal's latest results. |
| `write_scenario` | Adds a scenario to the proposal, or replaces the proposal's scenario with the same name. |
| `run_scenarios` | Runs scenarios (all, or `ids`) on the proposal's graph or the draft's (`on`), each 3 times; refused while the graph has errors. Results on the proposal are kept in it. Each result is short: the score, each failure once, and one failed transcript. |
| `propose` | Marks the proposal ready with a `summary` and the flagged issues it `addresses`; refused while the graph has errors. |

The edit tools' and `write_scenario`'s schemas are generated from the pydantic models, with every `$ref` inlined; the others are written by hand with `_object`. Strict mode is off, since the graph models allow extra keys.

The prompt's rules that shape what the user reviews:
- **Scope.** It helps with this agent and with building agents in the product, the clinic's own wording and policies included. Anything else (maths, general code, general knowledge) it declines in one line, with no tool calls, and offers what it can do.
- **Small edits.** On an agent that already has nodes, the Copilot never uses `write_graph`, except to build from guidelines over the starter `greeting` node a new agent starts with: it changes only what the evidence points at, one problem at a time, so the diff stays readable.
- **One job per node.** A new kind of request (cancelling, rescheduling) gets nodes of its own, reached from the node where the caller says what they want; it's never folded into another node's prompt as "if … otherwise …" branches. A node lists only the tools its job needs, and its task message stays a few sentences.
- **Builds arrive arranged, when it can.** Building from guidelines with a tool that moves cards (the demo's pasted `arrange_nodes`), it lays the new agent out as a tree growing to the right before it proposes. It never rearranges cards while fixing an agent unless asked, so a small change stays easy to find.
- **Missing tools go to the developers.** When something can't be built because the catalog lacks a tool, the summary and the last reply both end with a **For the developers** note the user can forward as is: a suggested tool name, what it does, its inputs and outputs, and the node that would call it.
- **The same holds for the Copilot's own tools.** Asked for something none of its tools does, such as moving cards on the canvas, it says so, makes no change and no proposal, and ends its reply with a **For the developers** note naming the Copilot tool it would need. A developer adds that tool in `CopilotTools.__init__` with `self._register(...)`, and restarts the backend. `docs/demo/arrange_nodes_tool.py` is such a tool, kept out of `tools.py` on purpose: the demo pastes it in live.

## The proposal

The Copilot's change, apart from your draft (`Proposal`, in `copilot/proposal.py`). It's the one type that changes its own data: every change goes through one of its methods, which keep the graph, the renames and the results in step.
- **Created on the round's first change**, an edit or a scenario, by `Conversation.open_proposal(draft)`, from the draft as it was then (`base`), and kept across rounds until you accept or discard it.
- **Holds** the edited `graph`, its `renames`, the `scenarios` the Copilot wrote, their latest `results` on the graph as it stands, the `summary`, the flagged issues it `addresses`, and the card positions it moved (`layout`, by node name; no shipped tool writes it, the demo's pasted `arrange_nodes` does). The API adds its `diff` and `issues`.
- **Results are only for the graph as it stands.** `Proposal.edit` drops all results, and `put_scenario` drops the result of a scenario it rewrites. `move_cards` doesn't touch the graph, so it keeps them. `record_results` keeps a run's results, each with its `run_id`, and `mark_ready` is what `propose` calls. The review shows a changed proposal with no results as untested.
- **Accept** saves the graph as the draft, its `layout` over the stored layout (other positions stay), the new scenarios to the agent, and marks each addressed issue (`addressed: {at, conversation, summary}`). It's refused if the draft changed since `base`, so your edits are never overwritten, if the graph has errors, or if an issue it addresses is gone. Every check runs before the first write, so a refused Accept changes nothing.
- **Discard** drops it, scenarios included.
- **New conversation** keeps the old conversation file, with any proposal in it.
- Proposal runs call with `target: "proposal"`; text calls aren't written to the call log, so they never reach production data.
- **Each result in `results` keeps the `run_id`** of the stored run it came from, so the editor's review opens it.
- **Each `run_scenarios` is stored as a run** through `ScenarioRuns`, like a run from the Scenarios tab ([scenarios.md](scenarios.md)), with progress saved after every call, and its id in the tool's result and in each `scenario_progress` event. The editor's chat opens it from there. A runner that breaks marks the stored run `error`, and the Copilot gets the failure as the tool's result.

## The live feed

Every step of a round is an `Event` (`copilot/events.py`) with an id that increases per agent: `text` (a piece of the reply), `tool_call`, `tool_result`, `edit` (the proposal's diff and issues), `scenario_progress`, `proposal_ready`, then `round_done` or `error`.

- **Events live in memory, for the latest round only** (`RoundFeed`). `GET /agents/{id}/copilot/events` replays them after the browser's last id, then follows until the round ends. After the round, the conversation file is the record.
- **A restart stops a running round.** Its events are gone, and the conversation reads `status: "error"`.

## Sample guidelines

`docs/samples/physio-clinic-guidelines.md` is a brief from a made-up physiotherapy clinic, for building an agent from nothing. One guideline (checking insurance coverage) needs a tool the catalog doesn't have, so a good build leaves it out and says so.

## Edits

An edit is a pydantic model in `copilot/edits.py`; `apply(graph, edit)` returns a new graph and leaves the old one as it was. `Edit` is a union picked by the `op` field, so one tool call's arguments parse into the right edit, and its JSON schema is the Copilot's tool schema. Every edit model refuses fields it doesn't name (`extra="forbid"`), so a mistyped field is an error, not a silent no-op.

| `op` | Does |
|---|---|
| `write_graph` | Replaces the whole graph, to build an agent from nothing. Keeps the current `voice_id` and `model` when the new graph leaves them out. |
| `add_node` | Adds a node: `name`, `task_messages`, and optionally `role_message`, `edges`, `tools`, `end`. |
| `update_node` | Changes the fields given (`name`, `task_messages`, `role_message`, `tools`, `end`); a field left out stays. A new name follows into edge targets and `initial_node`, unless another node shares the old name. |
| `remove_node` | Removes a node and the edges into it, unless another node still has its name. |
| `add_edge` | Adds an edge (`function`, `description`, `target`, `properties`, `required`) to a node. |
| `update_edge` | Changes the fields given; `rename` gives the function a new name. |
| `remove_edge` | Removes an edge. |
| `update_agent` | Changes `name`, `persona`, `initial_node`, `voice_id` or `model`. |
| `edit_text` | Replaces a passage, `old` with `new`, that appears exactly once in one node's texts (every task message, the role message, each edge's condition and field descriptions), or in the persona when no node is given. |

- **Nodes and edges are addressed by name**, never by position: a node by its name, an edge by its node and function.
- **Task messages are typed**: a list of `{role, content}`, role `developer` by default, so a node with several messages is fully editable.
- **An edit refuses only what would break addressing**, with an `EditError` the Copilot can act on, and nothing changes: a node or edge that isn't there (the message lists those that are), a name already taken (node names; functions within a node, edges and tools together), a blank name, and `edit_text` found zero times or more than once (the message says where each match is).
- **Anything else applies**, such as an edge to a node not added yet or a node nothing reaches, and the validator reports it. An agent can be built one edit at a time.

## Edits on the proposal

`Proposal` holds the graph the Copilot started from (`base`), the graph it's editing, and the renames between them.

- **`edit(edit, tool_names)`** applies one edit and returns the validator's issues for the new graph, as a compiler would. A refused edit raises and changes nothing.
- **`diff()`** compares the graph with `base`; **`issues(tool_names)`** validates it (`AgentGraph.issues`, which validates any graph, the draft included).
- **It records renames as they apply** (`Renames`, in `copilot/diff.py`): each renamed node's and edge's current name, and the name it had in `base`. A chain `a → b → c` is kept as `c` from `a`; renaming back drops it; removing a renamed node or edge drops it; `write_graph` clears them all, since a new graph says nothing about which node became which.
- **It's stored whole** in the conversation, renames included, so a proposal carries on across rounds and restarts.

## The diff

`diff(before, after, renames)` returns a `GraphDiff`: the agent fields that changed, then node changes and edge changes, each `added`, `removed` or `changed`, with each changed field's `before` and `after`. Nodes come in `after`'s order, then the removed ones.

- **Nodes match by name, and edges by node and function, after undoing the renames.** A renamed node or edge is one `changed` entry with `renamed_from`, and the name isn't listed as a field.
- **A reference that only followed a rename isn't a change**: an edge's `target` or the agent's `initial_node`.
- **A new node that takes a renamed node's old name is `added`**, and an edge moved to it shows its `target` changed, even though the name reads the same.
- **Without `renames`**, a renamed node is one removed and one added.

## Tests

- `test_copilot.py`, on the seeded scheduler: each edit and its refusals, a node with two task messages, an edit's issues, results kept by a card move and dropped by an edit, `mark_ready` refusing errors, the fix for calls that never reach `confirm` as one `edit_text` that changes one field, and the diff across renames.
- `test_copilot_round.py`: whole rounds on a scripted model, the items sent back (earlier rounds' long results trimmed, open tool calls answered), the step limit, failures, the proposal's lifecycle, and the tools on their own. The OpenAI client is a `MagicMock` whose responses are built from the SDK's own types (`copilot_script.py`); `root` and `deps` (the whole seed, and a runner whose runs pass) are in `conftest.py`.
- `test_demo_paste.py`: the demo's `arrange_nodes` block, pasted into a copy of `tools.py` after the line its header names: it lays cards in rows and leaves the graph alone. It fails if that line moves or changes, so the demo's paste instructions stay true.
- `test_copilot_api.py`: the routes, the event stream and its resume. `test_copilot_feed.py`: the feed and the stores. `test_redact.py`: redaction on every generated call.
- `test_copilot_live.py`, only with `make test-live`: the two jobs on the real API. Iteration: "what's wrong with the calls?" on the scheduler ends with a proposal that changes `offer_times`, a new scenario passing and the booking scenario still passing, made without `write_graph`, with no cancelling tool in `offer_times`. Building: the sample guidelines on a new agent end with a proposal without errors, its scenarios passing, insurance named in the summary, and a **For the developers** note in the summary and the last reply. A missing Copilot tool: asked to line up the cards on the canvas, it ends with a **For the developers** note and no proposal. Scope: asked a maths question and for a Python function, it answers neither, calls no tools and makes no proposal. They take minutes and cost money; `-s` prints what the Copilot said and did.
