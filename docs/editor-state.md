# Editor state

How the editor in `frontend/src/app/editor/` holds the agent you're editing, and how it stays fast.

## The store is a working copy

- **The backend is the source of truth.** The Zustand store (`editor.store.ts`) is the editor's working copy between saves, like an editor buffer over a file. Opening an agent calls `load` with the response of `GET /agents/{id}`. Saving sends the store's graph and layout back ([api.md](api.md)).
- **The store holds the graph in our own format** ([agent-format.md](agent-format.md)), not React Flow's nodes and edges. React Flow's are derived from it on every render (`graph-to-flow.ts`), so there is one copy of the graph, in the shape the backend stores and validates.
- **When the graph changes on the server** (a rewrite, for example), `setGraph` replaces the store's graph. Nodes whose name still matches keep their id, so the selection survives.

## Autosave, validation and Save

`DraftSync` (`draft-sync.ts`) keeps the backend's draft in step with the store. The editor route creates one per opened agent, starts it after `load`, and stops it when the editor closes. It reaches the backend only through `DraftApi`, which `draft-api.ts` builds from the generated client.

- **Changes are found by identity.** Every action replaces the graph or layout it edits, so the sync compares the store's objects with the last ones sent. An edit undone by hand still counts as a change.
- **Autosave runs every 30 seconds** and sends `PUT /agents/{id}/draft` with only the fields that changed. Dragging a card sends only `layout`, so it can't overwrite a graph that changed elsewhere.
- **`flush()` sends the pending draft at once** and resolves when the backend answers. Save calls it first. A test call or any other feature that reads the stored draft must call it first too.
- **Leaving the editor sends what's pending:** `stop()` flushes without waiting. It takes the store's contents at that moment, because the next editor may load another agent before the request runs. The save is kept per agent (`pendingSave`), and the editor route's loader waits for it, so reopening the agent at once can't load the draft from before it. A page refresh can still lose up to 30 seconds of edits.
- **Draft saves run one at a time,** in order, so an older body never lands after a newer one.
- **A failed draft save stays pending.** The status shows "Couldn't save", and the next tick sends the same changes again.
- **Live validation runs one second after the last graph change** (`POST /agents/validate`), not on every keystroke. Layout changes don't validate.
- **Issues for a stale graph are dropped.** An answer reaches the store only if the store still holds the graph it was asked about; the answer for the newer graph follows.
- **The status** (`saved`, `unsaved`, `saving`, `failed`) lives in its own small store, `useSaveStatus`, which the header reads.

### Issues and marks

- **An unnamed node's issues name it `""`,** so the strip can select it and a mark lands on its card.
- **An edge with no function is named `""`** everywhere an edge is matched by its function: selections, marks, issues, edits and deletes all go through `functionOf(edge)` (`edge.function ?? ''`). Compare with it, never with `edge.function` directly, or a function-less edge can't be selected, marked or deleted.
- **`issues` is always the full list,** from the agent's load, each draft save, each validation and a refused Save. The strip's Issues tab shows it, errors first, and its tab label is the counts. Clicking an issue selects its edge, its node, or nothing for an issue about the agent.
- **`marks` are the errors of a refused Save,** set by `markIssues`. Warnings never mark, and never block a save.
- **A mark clears as soon as its issue stops being reported.** `setIssues` keeps only the marks still in the new list, matched on node, function and message. With live validation, a fix clears its mark about a second later.
- **Where a mark lands:** an issue with a function marks that edge when the node has an edge with that function. Otherwise, as for a tool or an issue about the node itself, it marks the node's card. A duplicated name marks every card with that name.

## Edits go through actions

Components never change the graph directly: every edit is a store action, and each action keeps the graph consistent.

- **`renameNode`** also renames the node in every edge `target`, in `initial_node`, and in the layout. When another node shares the old name, references stay put, because they can't tell which node they meant. It refuses, returning `false`, a name another node already has: edges and positions find nodes by name, so the two would mix up.
- **`deleteNode`** also removes the edges into the node, its position and the selection, except the edges into, and the stored position of, a name another node still has. On the canvas, Delete and Backspace go through React Flow's `onDelete`, which also lists every edge of a deleted card; `ownEdges` leaves those to `deleteNode`.
- **`updateEdge`** refuses, returning `false`, a function another edge of the same node already has, empty included: edges are found by function, so two would act as one.
- **`connect`** names a new edge `go_to_<target>`, unique among the node's edge functions and tools, leaves its description empty, and selects it so the side panel asks for the condition.
- **Optional fields cleared** to `undefined` are removed from the object, so the stored JSON never gains `"key": null`.
- **The store never refuses an incomplete graph.** Empty names, missing descriptions and dangling targets are allowed, and so are duplicate names in a loaded draft, so it still draws. Only a rename or a function change that would create a duplicate is refused; the field then goes back and says why (`CommitField`). The backend's validator reports them as issues.

## Node ids are client-only

Our format identifies a node only by its editable `name`, and a draft may hold duplicate or empty names. React Flow needs a unique, stable id per node, so the store keeps `nodeIds`, one client-only id per node in the order of `graph.nodes`. Ids are never saved.

- Canvas node ids are these ids. Edge ids are `<node id>:<index>`, since a draft may repeat a function name in one node.
- The selection is `{kind: 'node', id}` or `{kind: 'edge', source, function}`, in the store.
- An edge to a duplicated name is drawn to the first node with that name. Cards with the same name share one stored position, and each repeat is drawn a little lower.

## Start and End are markers

They aren't nodes of the agent. Start is drawn from `initial_node`, and one shared End is drawn after every node with `end: true`. Their positions are stored in the layout under `__start` and `__end`. On the canvas:
- connecting Start to a card sets `initial_node`;
- connecting a card to End sets `end`, and deleting that edge clears it;
- markers can't be selected or deleted.

## Layout

`load` gives every node and marker a position: stored ones are kept, and dagre lays out the rest left to right (`layout.ts`). "Add node" puts the new card at the centre of the visible canvas, moved to the nearest spot no card or marker covers (`freeSpot`), so it's never off-screen or hidden under another card.

- **Branches share a column.** dagre ranks each node by its longest path from Start. The targets of one node's edges land in the same column, stacked and ordered to cross as few edges as possible.
- **A merge comes after the longest branch** that leads into it.
- **Loops don't break the layout.** dagre turns a back-edge around internally, so a step that leads back to an earlier node still lays out left to right.
- **dagre's node keys carry a prefix** (`node:<name>`), because dagre crashes on an edge from an empty key, and a draft may hold an unnamed node. Edges to a node that doesn't exist, including a missing start node, are left out of the layout.
- **dagre writes each node's position into the object passed to `setNode`,** so every node needs its own object. A shared one stacks every card on one spot. Dragging calls `moveNode`, which writes the position under the node's name.

## Keeping re-renders small

- **Components select slices:** each component reads only what it shows through a selector, such as one node's object. A selector that builds an object uses `useShallow`, so it re-renders only when one of the picked values changes.
- **Actions replace only the changed path.** Editing a node creates a new object for that node and a new `nodes` array. Every other node keeps its object, so selectors on them return the same value.
- **The mapping to React Flow is cached per node.** `toFlowNodes` reuses a card's flow node while its inputs are unchanged: the node object, position, selection, mark, active state, calls traffic, review change and measured size.
- **Cards and edges are `React.memo` components,** so React Flow skips any whose props didn't change. A keystroke in the side panel re-renders the panel and one card. A drag re-renders the moved card.
- **Measured sizes are kept by the canvas.** React Flow hides a node until it's measured, and treats a new node object without `measured` as unmeasured. The canvas stores sizes from `dimensions` changes and passes them back in.

## During a test call

- **`activeNode`** is the node a live call is in, set by the call panel from the bot's `node_changed` messages. The first card with that name gets the active style: a green border and glow (`ACTIVE_COLOR`), apart from the indigo selection and the red marks, and a "Live" label. On each change, `FollowActiveNode` zooms the canvas to that card. It's cleared when the call ends and when an agent is loaded.
- **`Canvas readOnly`** turns off dragging, connecting, deleting and "Add node" while a call runs. Panning, zooming and selecting still work. The page sets it while a call runs (the call panel's `onRunningChange`) and while the Copilot holds the lock (see the proposal review below).
- **The call panel takes the side panel's place** while it's open ([voice-runtime.md](voice-runtime.md), "The editor's call panel").

## The calls overlay

"Show calls", at the canvas's top right (`CallsOverlayControl`, in `app/editor/calls-overlay.tsx`), draws production call traffic on the canvas from the funnel ([calls.md](calls.md)).

- **`showCalls`** in the store turns it on; it's off when an agent is loaded. While it's off, nothing is fetched.
- **It counts one saved version at a time**: the current one, which callers reach, or the one before it, picked with two buttons (the second shows only when there are two versions). It fetches `GET /agents/{id}/funnel?version=` through `useFunnelQuery` in `app/calls/`. A version with no calls draws nothing, and the caption says so.
- **The draft is what's drawn**, so the counts land by node name: a node or edge the counted version didn't have shows 0.
- **The mapping is pure**, in `graph-to-flow.ts`, with the funnel as `traffic` in `FlowInput`:
  - each card gets `traffic: { calls, endedHere }`: calls that reached it, and calls that ended in it when it isn't an end node;
  - each edge gets `traffic: { count, share }`: Start the calls, an edge between cards its step (`"a → b"`, so two edges between the same nodes share one count), an end node's edge to End the calls that ended there.
- **The look:** a card shows "N calls"; a card where calls ended without reaching an end node gets an amber border and "N ended here" (`STRANDED_COLOR`; red marks, the green live node and the indigo selection win over it). An edge's label leads with its count and its stroke grows from 2 to 10 px with its share; an edge no call took is faded and dashed. Arrowheads are sized against the stroke, so they look the same on every edge.
- **The Start and End edges use `LabelledEdge` too**, as type `marker`, so they show counts; clicks and deletes still treat only `labelled` edges as graph edges.

## The strip and scenarios

The strip under the canvas (`Strip`, in `app/editor/strip.tsx`) is tabs over a short panel that folds away. The page passes the tabs: **Issues** (`IssuesSummary` as the label, `IssuesList` as the content) and **Scenarios** (`ScenariosPanel` from `app/scenarios/`).

- **A tab is mounted the first time it's opened, and kept.** A tab never opened fetches nothing, so the editor's own tests need no scenario handlers; leaving the Scenarios tab doesn't stop a run from polling.
- **A run tests the draft the backend holds**, so starting one calls `sync.readyForCall()` first, as a test call does: pending edits are sent, and a draft with errors marks them and doesn't run.
- **The run's progress is polled**: `useRunQuery` fetches `GET /agents/{id}/runs/{run id}` every 2 s (`RUN_POLL_MS`) while `status` is `running`, and never again once it ends, since a finished run doesn't change. The run the start answered with is put in the cache, so progress shows at once. When the run ends, the scenario list is fetched again for its last results.
- **A scenario's score opens its result in the right column** (`ScenarioResultPanel`), in place of the side panel: a tab per call, the expectations with failures first (each with its `description`, reason and quote), then the transcript. It reuses the call panel's `SpeechLine` and `FunctionCallLine`. A test call keeps the right column; scores don't open while it's there.
- **Deleting asks first**, since the scenario's file has no undo. A delete that fails says so in the tab's status line.

## The Copilot dock

The Copilot's column, left of the canvas (`app/copilot/`, [copilot.md](copilot.md) for the backend).

- **Open or collapsed.** When an agent's conversation first loads, the dock opens if it has turns or a round runs, and stays collapsed for a fresh agent (`useDockOpen`). After that only you open or collapse it, so New conversation keeps it open. Collapsed, it's a floating button over the canvas, with a spinner while a round runs.
- **The conversation is a query** (`GET /agents/{id}/copilot`). Sending (`useSendMessageMutation`) flushes the draft first, so the Copilot reads what the canvas shows; unlike a run, errors in the draft don't stop it. The answer, already `running`, goes into the query's cache.
- **The chat follows the newest line** while you're at the bottom; scrolled up to read, it stays where you are until you scroll back down.
- **The live round comes from the events** (`useLiveRound` in `live-round.ts`, over `copilot-feed.ts`). The stored conversation gets the Copilot's turn only when the round ends, so while it's `running` the dock follows `GET .../copilot/events` with an `EventSource` from the round's first event, which the backend replays, and builds the turn with `applyEvent`, a pure reducer. An event it already has is ignored.
- **The `EventSource` is closed by hand.** A browser's `EventSource` reconnects whenever a stream closes, and the backend closes it when the round ends. So it's closed on `round_done` and `error`, after which the conversation is fetched again and the live turn dropped. A drop mid-round (the browser's own `error` event, with no data) closes it too; `useLiveRound` fetches the conversation and, if it still runs, follows again with `after` set to the last event's id: at once after one drop, then after 1 s, 2 s, 4 s… up to 30 s while drops repeat with no event between (`retryDelay`). An event whose data isn't JSON ends the stream the same way. The backend's event named `error` and the browser's share the name: only the backend's carries data.
- **Each tool step is a line in words** (`describeStep`, `step-label.ts`): "Read call c-07", "Edited text in `offer_times`". Clicking one shows the raw call with the call panel's `FunctionCallLine`. A result with `error` reads "(failed)".
- **A scenario run shows progress, then each score.** A score opens the stored run in the right column, like a score in the Scenarios tab; `ScenarioResultPanel` says "On the Copilot's proposal" for those.
- **The Copilot's text is markdown**, rendered with `react-markdown`.
- **New agent from guidelines** is the New agent dialog's optional Guidelines field: it creates the agent, sends the guidelines as the Copilot's first message (`buildRequest`), then opens the editor, where the running conversation opens the dock. If the message fails, the dialog stays open on the agent it made, with its name fixed, and a retry only sends the message again.

## Reviewing a proposal

While the Copilot works or a proposal waits (`app/proposal/`), the editor shows the proposal as a diff and keeps the draft as the proposal's base.

- **The draft never holds the proposal.** `reviewGraph(proposal, layout)` builds a separate graph for the canvas: the proposal's graph plus the nodes and edges it removed (taken from `base`), with ids of its own (`review-0`…) and each node's and edge's change (`added`, `changed`, `removed`). `Canvas` draws it through its `view` prop; marks, the live call and the calls overlay are off while it does. Autosave can't send the proposal, because the store never has it.
- **Positions.** A card the Copilot moved (the proposal's `layout`) takes its new place, with no mark of its own; other known cards keep the draft's positions, a renamed node takes its old name's, and a new node takes `freeSpot` beside the node whose edge leads to it (nodes nothing leads to go right of the rest). An agent with no positions at all, such as one built from guidelines, is laid out by dagre. The canvas fits the view again when a review starts or ends, or gains or loses cards.
- **The lock.** While a message is on its way (the send mutation, by `sendKey`), while a round runs or while a proposal waits, the canvas is read-only, as during a test call, and the side panel's fields sit in a disabled native `fieldset`. A selection names either the draft's ids or the review's, so it's cleared each time the review starts or ends.
- **Live.** `useLiveRound` (`app/copilot/live-round.ts`) lives on the editor page, so it follows a round with the dock collapsed. Each `edit` event loads the conversation again, at most once a second (`PROPOSAL_REFRESH_MS`), and the review redraws from the new proposal.
- **Colours.** Added cards and edges are green, changed amber, removed red, dashed and faded (`CHANGE_COLORS` in `node-card.tsx`); a card carries an Added, Changed or Removed badge.
- **The strip** gains a **Changes** tab (`ChangesList`): a row per change in words, which selects its node or edge, and one row for the cards it moved ("Layout: 6 cards moved"; the Start and End markers can move with them, but don't count); the new scenarios; and every scenario's latest score on the proposal, which opens its run in the right column. The Issues tab shows the proposal's issues (`IssuesList` and `IssuesSummary` take a `view`).
- **The side panel** shows `ReviewPanel`, read-only: for the selected node or edge, each changed field (`FieldDiff`): a text field as one block with `diff`'s word diff, removed words in `<del>`, added in `<ins>`; a short value as "before → after". With nothing selected, the proposal's summary and the agent's changed fields.
- **Accept and Discard** sit in `ReviewBar`, across the top of the canvas, which also says why the canvas is locked. Accept calls the backend's accept route, which writes the draft, saves the proposal's scenarios and marks the flagged issues; then the store takes the proposal's graph with `setGraph(graph, positions, moved)`, keeping the review's positions for new nodes and taking the proposal's `layout` over its own for the cards it moved (autosave sends the layout whole, so the old places would otherwise go back), and autosave sends it back with the same graph and the new positions. A 409 (the draft changed since the proposal's base, the proposal has errors, or an issue it addresses is gone) shows the backend's reason. With graph changes and no scores, the bar says no scenarios ran since the last change. Discard drops the proposal and leaves the draft as it was.

## Colour scheme

React Flow 13's stylesheet declares `color-scheme: light dark` and picks its canvas colours with `light-dark()`, so the canvas would follow the OS mode. The canvas sets `colorScheme: 'dark'`, so it's always dark under the white cards, with light edges (`EDGE_COLOR`) and a light End marker. React Flow 13 has no `colorMode` prop.

## Side panel

Fields write to the store as you type. The node name, edge function name, field names and allowed values commit on blur or Enter instead, because they're references or parsed lists: a half-typed name would be a real rename. Each panel is keyed by its selection, so a draft never carries over to another node. The fields the validator requires (the agent's and a node's name, and an edge's function, condition and target) are MUI `required` fields, so their label ends with an asterisk. In tests, find them by role and name (`getByRole('textbox', { name: 'Name' })`): the label's text includes the asterisk, the accessible name doesn't.

## Tests

- `editor.store.test.ts` covers the actions.
- `graph-to-flow.test.ts` covers the mapping, and `ownEdges`, the canvas's filter for keyboard deletes.
- `layout.test.ts` covers `autoLayout`, with an unnamed node and a missing start node, and `freeSpot`.
- `draft-sync.test.ts` covers autosave, flush, validation, Save, `stop()`, `pendingSave` and `readyForCall`, with fake timers and a mocked `DraftApi`.
- `editor.test.tsx` renders the editor route with MSW. It needs handlers for the draft and validate routes, because the editor calls them on its own.
- `app/scenarios/scenarios.test.tsx` covers the Scenarios tab and the result panel, with the handlers in `scenarios.mock.ts`: a started run answers `running`, and the first poll, 2 s later, answers `done`. Tests that wait for scores use a longer timeout.

- `app/copilot/copilot.test.tsx` covers the live round's reducer, the step lines, and the dock on the editor route: open or collapsed, sending after the draft, following a round, catching up, following again after a drop or an unreadable event and `retryDelay`, the lock while a message is on its way, keeping your place when scrolled up, a score opening its run, and New conversation. Handlers are in `copilot.mock.ts`. jsdom has no `EventSource`, so `event-source.mock.ts` stubs it with a `vi.fn` that records each one opened; `emit` plays an event into it and `drop` drops it. `app/agents/agents.test.tsx` covers New agent from guidelines with the same stub, and a retry that only builds again, creating no second agent.
- `app/proposal/review.test.ts` covers the review graph (changes, kept, new and moved positions, removed nodes and edges, an agent built from nothing) and the Changes rows, the layout row included. `app/proposal/proposal.test.tsx` covers the review on the editor route: the locked canvas and its badges, the Changes tab and a field's word diff, a score opening its run, the proposal's issues, Accept, Accept keeping the moved cards' places, a refused Accept, a proposal with no scores since its last change, Discard, the lock before any proposal, and loading the proposal again on an `edit` event. Its fixture (`proposal.mock.ts`) changes the seeded scheduler: a sentence in `offer_times`, a rename, and a new node. React Flow keeps a card hidden until it's measured, which jsdom never does for a new card, so tests check a new card's badge is in the document, not visible.

The test setup unmounts before it resets the MSW handlers: a closing editor sends its pending draft to the test's handlers.

jsdom doesn't lay out, so the test setup stubs `ResizeObserver` and `DOMMatrixReadOnly`. React Flow then renders cards but no edges. Select a card with `fireEvent.click`: a full mouse sequence starts React Flow's drag, which needs a real window.
