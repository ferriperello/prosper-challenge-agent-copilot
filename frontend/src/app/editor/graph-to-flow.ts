import { type Edge, MarkerType, type Node } from '@xyflow/react';
import {
  END,
  edgesOf,
  functionOf,
  type Graph,
  type GraphNode,
  type Issue,
  type Layout,
  type NodeId,
  nodesOf,
  type Position,
  type Selection,
  START,
} from './editor.types';

export type CardData = { node: GraphNode; marked: boolean; active: boolean };
export type CardNode = Node<CardData, 'card'>;
export type MarkerNode = Node<{ label: 'Start' | 'End' }, 'marker'>;
export type FlowNode = CardNode | MarkerNode;
export type Measured = { width?: number; height?: number };

export interface FlowInput {
  graph: Graph;
  nodeIds: NodeId[];
  layout: Layout;
  selection: Selection;
  marks: Issue[];
  activeNode: string | null;
}

// What a card's flow node is built from; when none of it changed, the node object
// is reused, so React Flow and the memoized card skip it.
type CardInputs = {
  node: GraphNode;
  position: Position;
  selected: boolean;
  marked: boolean;
  active: boolean;
  measured: Measured | undefined;
};
type Cached = { inputs: CardInputs; flowNode: CardNode };
export type FlowNodeCache = Map<NodeId, Cached>;

// Positions compare by value (a nudged duplicate gets a new object each time); the rest by identity.
const sameInputs = (a: CardInputs, b: CardInputs) =>
  a.node === b.node &&
  a.selected === b.selected &&
  a.marked === b.marked &&
  a.active === b.active &&
  a.measured === b.measured &&
  a.position.x === b.position.x &&
  a.position.y === b.position.y;

// Whether a mark lands on this node's card: an issue about the node itself, or about a
// function that isn't one of its edges, such as a tool.
export const isCardMarked = (node: GraphNode, marks: Issue[]) =>
  marks.some(
    (mark) =>
      mark.node === (node.name ?? '') &&
      (mark.function == null || !edgesOf(node).some((edge) => functionOf(edge) === mark.function)),
  );

// Whether a mark lands on the edge `fn` out of `node`.
export const isEdgeMarked = (node: GraphNode, fn: string, marks: Issue[]) =>
  marks.some((mark) => mark.node === (node.name ?? '') && mark.function === fn);

// Cards with the same name share one stored position; each repeat is nudged down so
// it stays visible while the issues panel reports the duplicate.
const DUPLICATE_OFFSET = 32;

// React Flow's nodes: one card per graph node, plus the Start marker and one shared End.
export function toFlowNodes(
  input: FlowInput,
  measured: ReadonlyMap<string, Measured>,
  cache: FlowNodeCache,
): FlowNode[] {
  const { graph, nodeIds, layout, selection, marks, activeNode } = input;
  const seen = new Map<string, number>();
  const live = new Set<NodeId>();

  const cards = nodesOf(graph).map((node, i): CardNode => {
    const id = nodeIds[i];
    live.add(id);
    const name = node.name ?? '';
    const repeat = seen.get(name) ?? 0;
    seen.set(name, repeat + 1);
    const stored = layout[name] ?? { x: 0, y: 0 };
    const inputs: CardInputs = {
      node,
      position: repeat ? { x: stored.x, y: stored.y + repeat * DUPLICATE_OFFSET } : stored,
      selected: selection?.kind === 'node' && selection.id === id,
      marked: isCardMarked(node, marks),
      active: activeNode === name,
      measured: measured.get(id),
    };
    const cached = cache.get(id);
    if (cached && sameInputs(cached.inputs, inputs)) return cached.flowNode;
    const flowNode: CardNode = {
      id,
      type: 'card',
      position: inputs.position,
      selected: inputs.selected,
      measured: inputs.measured,
      data: { node, marked: inputs.marked, active: inputs.active },
    };
    cache.set(id, { inputs, flowNode });
    return flowNode;
  });
  for (const id of cache.keys()) if (!live.has(id)) cache.delete(id);

  const marker = (id: typeof START | typeof END, label: 'Start' | 'End'): MarkerNode => ({
    id,
    type: 'marker',
    position: layout[id] ?? { x: 0, y: 0 },
    measured: measured.get(id),
    deletable: false,
    selectable: false,
    data: { label },
  });
  return [marker(START, 'Start'), ...cards, marker(END, 'End')];
}

// Edges and arrowheads share one colour, light enough to stand out on the dark canvas.
export const EDGE_COLOR = '#cbd5e1';
export const EDGE_SELECTED_COLOR = '#a5b4fc';
export const EDGE_MARKED_COLOR = '#f87171';
const arrow = { type: MarkerType.ArrowClosed, width: 18, height: 18, color: EDGE_COLOR };
// The Start and End edges use React Flow's default edge; this draws them like the others.
const markerEdgeStyle = { stroke: EDGE_COLOR, strokeWidth: 2 };

// React Flow's edges: each graph edge labelled with its description, Start to the
// initial node, and each `end` node to End. An edge whose target names no node isn't
// drawn; the issues panel reports it.
export function toFlowEdges(
  graph: Graph,
  nodeIds: NodeId[],
  selection: Selection,
  marks: Issue[],
): Edge[] {
  const nodes = nodesOf(graph);
  // The first node with each name; edges to a duplicated name go to it.
  const idByName = new Map<string, NodeId>();
  nodes.forEach((node, i) => {
    if (!idByName.has(node.name ?? '')) idByName.set(node.name ?? '', nodeIds[i]);
  });

  const edges: Edge[] = [];
  const initial = idByName.get(graph.initial_node ?? '');
  if (initial) {
    edges.push({
      id: `${START}->${initial}`,
      source: START,
      target: initial,
      deletable: false,
      selectable: false,
      markerEnd: arrow,
      style: markerEdgeStyle,
    });
  }
  nodes.forEach((node, i) => {
    const source = nodeIds[i];
    edgesOf(node).forEach((edge, j) => {
      const target = idByName.get(edge.target ?? '');
      if (!target) return;
      edges.push({
        // By position, not function name: a draft may repeat a function name in one node.
        id: `${source}:${j}`,
        type: 'labelled',
        source,
        target,
        label: edge.description || edge.function || undefined,
        selected:
          selection?.kind === 'edge' &&
          selection.source === source &&
          selection.function === functionOf(edge),
        data: {
          function: functionOf(edge),
          marked: isEdgeMarked(node, functionOf(edge), marks),
        },
        markerEnd: arrow,
      });
    });
    if (node.end) {
      edges.push({
        id: `${source}->${END}`,
        source,
        target: END,
        markerEnd: arrow,
        style: markerEdgeStyle,
      });
    }
  });
  return edges;
}
