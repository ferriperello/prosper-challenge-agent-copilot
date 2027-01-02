import { create } from 'zustand';
import {
  edgesOf,
  functionOf,
  type Graph,
  type GraphEdge,
  type GraphNode,
  type Issue,
  type Layout,
  type MarkerKey,
  type NodeId,
  nodesOf,
  type Position,
  type Selection,
} from './editor.types';
import { autoLayout, freeSpot } from './layout';

// The editor's working copy of one agent. The backend stays the source of truth:
// `load` fills the store from GET /agents/{id}, and autosave sends it back.
// Every edit goes through an action, and each action keeps the graph consistent:
// a rename follows into edge targets, `initial_node` and the layout.
// Actions replace only the objects along the changed path, so components that
// select an unchanged node or edge don't re-render.
export interface EditorState {
  agentId: string | null;
  graph: Graph;
  // The client-only id of each node, in the same order as `graph.nodes`.
  nodeIds: NodeId[];
  // A position for every node name and marker: stored ones, plus dagre's for the rest.
  layout: Layout;
  selection: Selection;
  issues: Issue[];
  // Nodes and edges marked after a refused Save or call.
  marks: Issue[];
  // The node a live test call is in.
  activeNode: string | null;
  // Whether the canvas shows production call traffic.
  showCalls: boolean;

  load: (agentId: string, graph: Graph, layout: Layout, issues: Issue[]) => void;
  // The node a live test call is in, or null when no call runs.
  setActiveNode: (name: string | null) => void;
  setShowCalls: (show: boolean) => void;
  // The latest issues for the current graph; marks whose issue is gone are cleared.
  setIssues: (issues: Issue[]) => void;
  // Marks the error issues' nodes and edges, after a refused Save or call; warnings never mark.
  markIssues: (issues: Issue[]) => void;
  // Replaces the graph, such as after a rewrite on the server; ids of nodes whose name
  // still matches are kept, so the selection survives. `positions` places nodes the
  // layout doesn't have yet, such as an accepted proposal's new nodes; `moved` replaces
  // positions it has, such as the cards an accepted proposal moved.
  setGraph: (graph: Graph, positions?: Layout, moved?: Layout) => void;
  select: (selection: Selection) => void;

  updateAgent: (fields: Partial<Pick<Graph, 'name' | 'persona' | 'voice_id' | 'model'>>) => void;
  // Adds a node centred on `center` (flow coordinates), or the nearest free spot.
  addNode: (center: Position) => NodeId;
  // False, changing nothing, when another node already has the name.
  renameNode: (id: NodeId, name: string) => boolean;
  updateNode: (id: NodeId, fields: Partial<Omit<GraphNode, 'name' | 'edges'>>) => void;
  deleteNode: (id: NodeId) => void;
  setInitialNode: (id: NodeId) => void;
  setEnd: (id: NodeId, end: boolean) => void;
  moveNode: (key: NodeId | MarkerKey, x: number, y: number) => void;

  // A new edge gets the function `go_to_<target>`, made unique in its node, and an
  // empty description, and becomes the selection.
  connect: (source: NodeId, target: NodeId) => void;
  // False, changing nothing, when another edge of the node already has the new function.
  updateEdge: (source: NodeId, fn: string, fields: Partial<GraphEdge>) => boolean;
  deleteEdge: (source: NodeId, fn: string) => void;
}

let lastId = 0;
const newId = (): NodeId => `n${++lastId}`;

const emptyGraph: Graph = { name: '', initial_node: '', nodes: [] };

// A copy of `object` with `fields` applied; a field set to `undefined` is removed,
// so clearing an optional field doesn't leave `"key": null` in the stored JSON.
function patch<T extends object>(object: T, fields: Partial<T>): T {
  const next = { ...object, ...fields };
  for (const key of Object.keys(fields) as (keyof T)[]) {
    if (fields[key] === undefined) delete next[key];
  }
  return next;
}

// `base`, or `base_2`, `base_3`, ... : the first one not in `taken`.
export function uniqueName(base: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  if (!used.has(base)) return base;
  let n = 2;
  while (used.has(`${base}_${n}`)) n++;
  return `${base}_${n}`;
}

// Issues have no id; the same node, function and message is the same issue.
const issueKey = (issue: Issue) => `${issue.node ?? ''}|${issue.function ?? ''}|${issue.message}`;

// Function names must be valid tool names: letters, digits and underscores.
const toFunctionPart = (name: string) => name.replace(/[^A-Za-z0-9_]+/g, '_') || 'node';

// Whether a node other than the one at `except` is called `name`.
const nameTakenElsewhere = (nodes: GraphNode[], name: string, except: number) =>
  nodes.some((node, i) => i !== except && node.name === name);

export const useEditorStore = create<EditorState>()((set, get) => {
  // The index of a node in `graph.nodes`, from its id; -1 if it's gone.
  const indexOf = (id: NodeId) => get().nodeIds.indexOf(id);

  const replaceNode = (index: number, node: GraphNode) => {
    const nodes = [...nodesOf(get().graph)];
    nodes[index] = node;
    set({ graph: { ...get().graph, nodes } });
  };

  return {
    agentId: null,
    graph: emptyGraph,
    nodeIds: [],
    layout: {},
    selection: null,
    issues: [],
    marks: [],
    activeNode: null,
    showCalls: false,

    load: (agentId, graph, layout, issues) =>
      set({
        agentId,
        graph,
        nodeIds: nodesOf(graph).map(newId),
        layout: autoLayout(graph, layout),
        selection: null,
        issues,
        marks: [],
        activeNode: null,
        showCalls: false,
      }),

    setGraph: (graph, positions = {}, moved = {}) => {
      const { graph: oldGraph, nodeIds: oldIds, selection, layout } = get();
      // Each new node takes the id of the first unclaimed old node with its name.
      const free = nodesOf(oldGraph).map((node, i) => ({ name: node.name, id: oldIds[i] }));
      const nodeIds = nodesOf(graph).map((node) => {
        const match = free.findIndex((old) => old.name === node.name);
        return match === -1 ? newId() : free.splice(match, 1)[0].id;
      });
      const stillThere = (id: NodeId) => nodeIds.includes(id);
      const keep =
        selection?.kind === 'node'
          ? stillThere(selection.id)
          : selection?.kind === 'edge'
            ? stillThere(selection.source) &&
              edgesOf(nodesOf(graph)[nodeIds.indexOf(selection.source)]).some(
                (edge) => functionOf(edge) === selection.function,
              )
            : true;
      set({
        graph,
        nodeIds,
        layout: autoLayout(graph, { ...positions, ...layout, ...moved }),
        selection: keep ? selection : null,
      });
    },

    setActiveNode: (name) => set({ activeNode: name }),
    setShowCalls: (show) => set({ showCalls: show }),

    setIssues: (issues) => {
      const reported = new Set(issues.map(issueKey));
      const marks = get().marks.filter((mark) => reported.has(issueKey(mark)));
      set({ issues, ...(marks.length !== get().marks.length ? { marks } : {}) });
    },
    markIssues: (issues) => set({ marks: issues.filter((issue) => issue.severity === 'error') }),

    select: (selection) => set({ selection }),

    updateAgent: (fields) => set({ graph: patch(get().graph, fields) }),

    addNode: (center) => {
      const { graph, nodeIds, layout } = get();
      const nodes = nodesOf(graph);
      const name = uniqueName(
        'new_node',
        nodes.map((n) => n.name ?? ''),
      );
      const id = newId();
      set({
        graph: {
          ...graph,
          nodes: [
            ...nodes,
            { name, task_messages: [{ role: 'developer', content: '' }], edges: [] },
          ],
        },
        nodeIds: [...nodeIds, id],
        // Where the user is looking, moved to the nearest spot no card covers.
        layout: { ...layout, [name]: freeSpot(center, Object.values(layout)) },
        selection: { kind: 'node', id },
      });
      return id;
    },

    renameNode: (id, name) => {
      const { graph, layout } = get();
      const nodes = nodesOf(graph);
      const index = indexOf(id);
      if (index === -1) return false;
      const old = nodes[index].name ?? '';
      if (name === old) return true;
      // Edges and positions find nodes by name, so a shared name would mix two nodes up.
      if (nameTakenElsewhere(nodes, name, index)) return false;

      // References follow the rename only when the old name was this node's alone;
      // with a duplicate, they can't tell which node they meant, so they stay.
      const follow = !nameTakenElsewhere(nodes, old, index);
      const nextNodes = nodes.map((node, i) => {
        const renamed = i === index ? { ...node, name } : node;
        if (!follow || !edgesOf(node).some((edge) => edge.target === old)) return renamed;
        return {
          ...renamed,
          edges: edgesOf(node).map((edge) =>
            edge.target === old ? { ...edge, target: name } : edge,
          ),
        };
      });

      const nextLayout = { ...layout };
      if (layout[old] && !nextLayout[name]) nextLayout[name] = layout[old];
      if (follow) delete nextLayout[old];

      set({
        graph: {
          ...graph,
          nodes: nextNodes,
          ...(follow && graph.initial_node === old ? { initial_node: name } : {}),
        },
        layout: nextLayout,
      });
      return true;
    },

    updateNode: (id, fields) => {
      const index = indexOf(id);
      if (index === -1) return;
      replaceNode(index, patch(nodesOf(get().graph)[index], fields));
    },

    deleteNode: (id) => {
      const { graph, nodeIds, layout, selection } = get();
      const nodes = nodesOf(graph);
      const index = indexOf(id);
      if (index === -1) return;
      const name = nodes[index].name ?? '';
      const alone = !nameTakenElsewhere(nodes, name, index);

      // Edges into the node go with it, unless another node still answers to its name.
      const nextNodes = nodes
        .filter((_, i) => i !== index)
        .map((node) =>
          alone && edgesOf(node).some((edge) => edge.target === name)
            ? { ...node, edges: edgesOf(node).filter((edge) => edge.target !== name) }
            : node,
        );
      const nextLayout = { ...layout };
      if (alone) delete nextLayout[name];
      const selected =
        (selection?.kind === 'node' && selection.id === id) ||
        (selection?.kind === 'edge' && selection.source === id);

      set({
        graph: { ...graph, nodes: nextNodes },
        nodeIds: nodeIds.filter((_, i) => i !== index),
        layout: nextLayout,
        selection: selected ? null : selection,
      });
    },

    setInitialNode: (id) => {
      const index = indexOf(id);
      if (index === -1) return;
      set({ graph: { ...get().graph, initial_node: nodesOf(get().graph)[index].name ?? '' } });
    },

    setEnd: (id, end) => {
      const index = indexOf(id);
      if (index === -1) return;
      replaceNode(index, patch(nodesOf(get().graph)[index], { end: end || undefined }));
    },

    moveNode: (key, x, y) => {
      const index = indexOf(key);
      const name = index === -1 ? key : (nodesOf(get().graph)[index].name ?? '');
      set({ layout: { ...get().layout, [name]: { x, y } } });
    },

    connect: (source, target) => {
      const nodes = nodesOf(get().graph);
      const from = indexOf(source);
      const to = indexOf(target);
      if (from === -1 || to === -1) return;
      const node = nodes[from];
      const targetName = nodes[to].name ?? '';
      // Unique among the node's edge functions and tools: the LLM sees them together.
      const fn = uniqueName(`go_to_${toFunctionPart(targetName)}`, [
        ...edgesOf(node).map((edge) => edge.function ?? ''),
        ...(node.tools ?? []),
      ]);
      replaceNode(from, {
        ...node,
        edges: [...edgesOf(node), { function: fn, description: '', target: targetName }],
      });
      set({ selection: { kind: 'edge', source, function: fn } });
    },

    updateEdge: (source, fn, fields) => {
      const index = indexOf(source);
      if (index === -1) return false;
      const node = nodesOf(get().graph)[index];
      // Edges are found by function, so a shared one would make two edges act as one.
      const renamed = 'function' in fields ? (fields.function ?? '') : fn;
      if (renamed !== fn && edgesOf(node).some((edge) => functionOf(edge) === renamed))
        return false;
      replaceNode(index, {
        ...node,
        edges: edgesOf(node).map((edge) => (functionOf(edge) === fn ? patch(edge, fields) : edge)),
      });
      // A renamed function keeps its edge selected.
      const { selection } = get();
      if (
        fields.function !== undefined &&
        selection?.kind === 'edge' &&
        selection.source === source &&
        selection.function === fn
      ) {
        set({ selection: { ...selection, function: fields.function ?? '' } });
      }
      return true;
    },

    deleteEdge: (source, fn) => {
      const index = indexOf(source);
      if (index === -1) return;
      const node = nodesOf(get().graph)[index];
      replaceNode(index, {
        ...node,
        edges: edgesOf(node).filter((edge) => functionOf(edge) !== fn),
      });
      const { selection } = get();
      if (selection?.kind === 'edge' && selection.source === source && selection.function === fn) {
        set({ selection: null });
      }
    },
  };
});
