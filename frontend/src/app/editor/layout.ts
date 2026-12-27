import { Graph as DagreGraph, layout as runDagre } from '@dagrejs/dagre';
import {
  END,
  edgesOf,
  type Graph,
  type Layout,
  nodesOf,
  type Position,
  START,
} from './editor.types';

// Sizes dagre lays out with; the card and marker components match them.
export const CARD = { width: 240, height: 96 };
export const MARKER = { width: 96, height: 36 };

// Positions for every node and marker: the stored ones are kept, and dagre's
// left-to-right layout places the rest. Positions are top-left corners.
// dagre ranks nodes by their longest path from Start, so the targets of one node's
// edges share a column, stacked, and a node where branches meet comes after the longest one.
export function autoLayout(graph: Graph, stored: Layout): Layout {
  const nodes = nodesOf(graph);
  const missing = [START, END, ...nodes.map((n) => n.name ?? '')].filter((key) => !stored[key]);
  if (missing.length === 0) return stored;

  // dagre's key for a layout key: node names get a prefix, because dagre breaks on an
  // edge from an empty key, and a draft may hold an unnamed node.
  const key = (name: string) => (name === START || name === END ? name : `node:${name}`);

  const g = new DagreGraph();
  // `ranksep` leaves room between columns for an edge's two-line label.
  g.setGraph({ rankdir: 'LR', nodesep: 50, ranksep: 200 });
  g.setDefaultEdgeLabel(() => ({}));
  // dagre writes each node's x and y into the object it's given, so every node needs its own.
  g.setNode(START, { ...MARKER });
  g.setNode(END, { ...MARKER });
  for (const node of nodes) g.setNode(key(node.name ?? ''), { ...CARD });
  if (graph.initial_node && g.hasNode(key(graph.initial_node)))
    g.setEdge(START, key(graph.initial_node));
  for (const node of nodes) {
    for (const edge of edgesOf(node)) {
      if (edge.target && g.hasNode(key(edge.target)))
        g.setEdge(key(node.name ?? ''), key(edge.target));
    }
    if (node.end) g.setEdge(key(node.name ?? ''), END);
  }
  runDagre(g);

  const placed: Layout = { ...stored };
  for (const name of missing) {
    const { x, y, width, height } = g.node(key(name));
    placed[name] = { x: Math.round(x - width / 2), y: Math.round(y - height / 2) };
  }
  return placed;
}

// Space kept clear around a card, so a new one never touches an existing one.
const GAP = 24;
const STEP = 40;

// The top-left corner for a new card centred on `center`, or the nearest spot to it
// that no existing card or marker covers. Cards are taken at their layout size; a card
// with a long prompt can be taller, which GAP absorbs.
export function freeSpot(center: Position, taken: Position[]): Position {
  const want = {
    x: Math.round(center.x - CARD.width / 2),
    y: Math.round(center.y - CARD.height / 2),
  };
  const free = (p: Position) =>
    !taken.some(
      (t) => Math.abs(t.x - p.x) < CARD.width + GAP && Math.abs(t.y - p.y) < CARD.height + GAP,
    );

  // Candidates on a grid around the wanted spot, nearest first.
  const candidates: Position[] = [];
  for (let i = -20; i <= 20; i++) {
    for (let j = -20; j <= 20; j++) candidates.push({ x: want.x + i * STEP, y: want.y + j * STEP });
  }
  const distance = (p: Position) => (p.x - want.x) ** 2 + (p.y - want.y) ** 2;
  candidates.sort((a, b) => distance(a) - distance(b));
  return candidates.find(free) ?? want;
}
