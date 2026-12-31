import { type Edge, type EdgeMarker, MarkerType, type Node } from '@xyflow/react';
import type { Funnel } from 'client/types.gen';
import {
  type Change,
  type ChangeMarks,
  END,
  edgeKey,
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

// What the calls overlay shows on a card: calls that reached the node, and calls that
// ended there although it doesn't end the call.
export type CardTraffic = { calls: number; endedHere: number };
// What it shows on an edge: calls that took it, and their share of all calls.
export type EdgeTraffic = { count: number; share: number };

export type CardData = {
  node: GraphNode;
  marked: boolean;
  active: boolean;
  traffic: CardTraffic | null;
  // How the proposal under review changes this node; absent when unchanged or not reviewing.
  change?: Change;
};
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
  // The funnel the calls overlay draws, or null when it's off.
  traffic: Funnel | null;
  // While a proposal is reviewed, how it changes each node and edge.
  changes?: ChangeMarks | null;
}

// What a card's flow node is built from; when none of it changed, the node object
// is reused, so React Flow and the memoized card skip it.
type CardInputs = {
  node: GraphNode;
  position: Position;
  selected: boolean;
  marked: boolean;
  active: boolean;
  traffic: CardTraffic | null;
  change: Change | undefined;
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
  a.traffic?.calls === b.traffic?.calls &&
  a.traffic?.endedHere === b.traffic?.endedHere &&
  a.change === b.change &&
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

// A card's traffic: calls that reached it, and calls that ended in it when it isn't an
// end node, which means the agent stopped somewhere it shouldn't.
export const cardTraffic = (node: GraphNode, funnel: Funnel): CardTraffic => {
  const name = node.name ?? '';
  return {
    calls: funnel.nodes[name] ?? 0,
    endedHere: node.end ? 0 : (funnel.last_nodes[name] ?? 0),
  };
};

// The funnel counts steps by node names, as "a → b"; two edges between the same
// nodes share one count.
export const stepKey = (source: string, target: string) => `${source} → ${target}`;

const edgeTraffic = (count: number, funnel: Funnel): EdgeTraffic => ({
  count,
  share: funnel.calls ? count / funnel.calls : 0,
});

// An edge's stroke grows with its share of calls, from 2 px to 10 px.
export const edgeWidth = (traffic: EdgeTraffic | null) => (traffic ? 2 + 8 * traffic.share : 2);

// Cards with the same name share one stored position; each repeat is nudged down so
// it stays visible while the issues panel reports the duplicate.
const DUPLICATE_OFFSET = 32;

// React Flow's nodes: one card per graph node, plus the Start marker and one shared End.
export function toFlowNodes(
  input: FlowInput,
  measured: ReadonlyMap<string, Measured>,
  cache: FlowNodeCache,
): FlowNode[] {
  const { graph, nodeIds, layout, selection, marks, activeNode, traffic, changes } = input;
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
      traffic: traffic ? cardTraffic(node, traffic) : null,
      change: changes?.nodes[id],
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
      data: {
        node,
        marked: inputs.marked,
        active: inputs.active,
        traffic: inputs.traffic,
        change: inputs.change,
      },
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
const ARROW_SIZE = 18;
// SVG scales an arrowhead with its edge's stroke, so a wider edge gets a smaller size
// and every arrowhead looks the same.
const arrowFor = (width: number): EdgeMarker => ({
  type: MarkerType.ArrowClosed,
  width: (ARROW_SIZE * 2) / width,
  height: (ARROW_SIZE * 2) / width,
  color: EDGE_COLOR,
});
// The Start and End edges are drawn like the others, without a condition to show.
const markerEdgeStyle = { stroke: EDGE_COLOR, strokeWidth: 2 };

// React Flow's edges: each graph edge labelled with its description, Start to the
// initial node, and each `end` node to End. An edge whose target names no node isn't
// drawn; the issues panel reports it. With `traffic`, each edge carries its count: Start
// the calls, an edge between cards its step, and an end node's edge to End the calls
// that ended there.
export function toFlowEdges(
  graph: Graph,
  nodeIds: NodeId[],
  selection: Selection,
  marks: Issue[],
  traffic: Funnel | null = null,
  changes: ChangeMarks | null = null,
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
    const count = traffic ? edgeTraffic(traffic.calls, traffic) : null;
    edges.push({
      id: `${START}->${initial}`,
      type: 'marker',
      source: START,
      target: initial,
      deletable: false,
      selectable: false,
      markerEnd: arrowFor(edgeWidth(count)),
      style: markerEdgeStyle,
      data: { traffic: count },
    });
  }
  nodes.forEach((node, i) => {
    const source = nodeIds[i];
    edgesOf(node).forEach((edge, j) => {
      const target = idByName.get(edge.target ?? '');
      if (!target) return;
      const count = traffic
        ? edgeTraffic(traffic.steps[stepKey(node.name ?? '', edge.target ?? '')] ?? 0, traffic)
        : null;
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
          traffic: count,
          change: changes?.edges[edgeKey(source, functionOf(edge))],
        },
        markerEnd: arrowFor(edgeWidth(count)),
      });
    });
    if (node.end) {
      const count = traffic ? edgeTraffic(traffic.last_nodes[node.name ?? ''] ?? 0, traffic) : null;
      edges.push({
        id: `${source}->${END}`,
        type: 'marker',
        source,
        target: END,
        markerEnd: arrowFor(edgeWidth(count)),
        style: markerEdgeStyle,
        data: { traffic: count },
      });
    }
  });
  return edges;
}
