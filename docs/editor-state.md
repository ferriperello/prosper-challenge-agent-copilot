# Editor state

How the editor in `frontend/src/app/editor/` holds the agent you're editing, and how it stays fast.

## The store is a working copy

- **The backend is the source of truth.** The Zustand store (`editor.store.ts`) is the editor's working copy between saves, like an editor buffer over a file. Opening an agent calls `load` with the response of `GET /agents/{id}`. Saving sends the store's graph and layout back ([api.md](api.md)).
- **The store holds the graph in our own format** ([agent-format.md](agent-format.md)), not React Flow's nodes and edges. React Flow's are derived from it on every render (`graph-to-flow.ts`), so there is one copy of the graph, in the shape the backend stores and validates.
- **When the graph changes on the server** (a rewrite, for example), `setGraph` replaces the store's graph. Nodes whose name still matches keep their id, so the selection survives.

## Edits go through actions

Components never change the graph directly: every edit is a store action, and each action keeps the graph consistent.

- **`renameNode`** also renames the node in every edge `target`, in `initial_node`, and in the layout. When another node shares the old name, references stay put, because they can't tell which node they meant.
- **`deleteNode`** also removes the edges into the node, its position and the selection.
- **`connect`** names a new edge `go_to_<target>`, unique among the node's edge functions and tools, leaves its description empty, and selects it so the side panel asks for the condition.
- **Optional fields cleared** to `undefined` are removed from the object, so the stored JSON never gains `"key": null`.
- **The store never refuses an incomplete graph.** Empty or duplicate names, missing descriptions and dangling targets are allowed. The backend's validator reports them as issues.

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
- **dagre writes each node's position into the object passed to `setNode`,** so every node needs its own object. A shared one stacks every card on one spot. Dragging calls `moveNode`, which writes the position under the node's name.

## Keeping re-renders small

- **Components select slices:** each component reads only what it shows through a selector, such as one node's object. A selector that builds an object uses `useShallow`, so it re-renders only when one of the picked values changes.
- **Actions replace only the changed path.** Editing a node creates a new object for that node and a new `nodes` array. Every other node keeps its object, so selectors on them return the same value.
- **The mapping to React Flow is cached per node.** `toFlowNodes` reuses a card's flow node while its inputs are unchanged: the node object, position, selection, mark, active state and measured size.
- **Cards and edges are `React.memo` components,** so React Flow skips any whose props didn't change. A keystroke in the side panel re-renders the panel and one card. A drag re-renders the moved card.
- **Measured sizes are kept by the canvas.** React Flow hides a node until it's measured, and treats a new node object without `measured` as unmeasured. The canvas stores sizes from `dimensions` changes and passes them back in.

## Colour scheme

React Flow 13's stylesheet declares `color-scheme: light dark` and picks its canvas colours with `light-dark()`, so the canvas would follow the OS mode. The canvas sets `colorScheme: 'dark'`, so it's always dark under the white cards, with light edges (`EDGE_COLOR`) and a light End marker. React Flow 13 has no `colorMode` prop.

## Side panel

Fields write to the store as you type. The node name, edge function name, field names and allowed values commit on blur or Enter instead, because they're references or parsed lists: a half-typed name would be a real rename. Each panel is keyed by its selection, so a draft never carries over to another node.

## Tests

- `editor.store.test.ts` covers the actions.
- `graph-to-flow.test.ts` covers the mapping.
- `editor.test.tsx` renders the editor route with MSW.

jsdom doesn't lay out, so the test setup stubs `ResizeObserver` and `DOMMatrixReadOnly`. React Flow then renders cards but no edges. Select a card with `fireEvent.click`: a full mouse sequence starts React Flow's drag, which needs a real window.
