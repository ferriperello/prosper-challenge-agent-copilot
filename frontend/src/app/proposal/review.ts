import type { NodeChange, ProposalView } from 'client/types.gen';
import {
  type Change,
  type ChangeMarks,
  edgeKey,
  edgesOf,
  type Graph,
  type GraphNode,
  type Layout,
  type NodeId,
  nodesOf,
  type Position,
} from '../editor/editor.types';
import { autoLayout, CARD, freeSpot } from '../editor/layout';

// What the canvas draws while a proposal is open: the proposal's graph, plus the nodes
// and edges it removed, each node and edge marked with its change.
export interface ReviewGraph {
  graph: Graph;
  // Ids of their own, apart from the draft's, so a selection never mixes the two.
  nodeIds: NodeId[];
  // By node id, and by `edgeKey` for edges; absent means unchanged.
  changes: ChangeMarks;
  // A card the Copilot moved takes its new place; other known cards keep theirs; a renamed
  // node keeps its old name's; a new node takes the free spot beside the node leading to it.
  // An agent with no positions is laid out by dagre.
  layout: Layout;
}

// The ids a review graph gives its nodes, by position.
export const reviewNodeId = (index: number): NodeId => `review-${index}`;

// The space between a node and a new node it leads to.
const COLUMN = CARD.width + 160;

// The review graph for a proposal, over the draft's layout.
export function reviewGraph(proposal: ProposalView, layout: Layout): ReviewGraph {
  const { base, graph } = proposal;
  const diff = { nodes: proposal.diff.nodes ?? [], edges: proposal.diff.edges ?? [] };
  const kept = nodesOf(graph).map((node) => ({ ...node, edges: [...edgesOf(node)] }));
  const removedNodes = diff.nodes.filter((change) => change.change === 'removed');
  const removedNames = new Set(removedNodes.map((change) => change.node));
  const baseNode = (name: string) => nodesOf(base).find((node) => (node.name ?? '') === name);
  const oldName = (name: string) =>
    diff.nodes.find((change) => change.node === name && change.change === 'changed')
      ?.renamed_from ?? name;

  // An edge removed from a node that stays is drawn again, faded, from the base graph.
  for (const change of diff.edges) {
    if (change.change !== 'removed' || removedNames.has(change.node)) continue;
    const owner = kept.find((node) => (node.name ?? '') === change.node);
    const old = edgesOf(baseNode(oldName(change.node)) ?? {}).find(
      (edge) => (edge.function ?? '') === change.function,
    );
    if (owner && old) owner.edges.push(old);
  }
  const gone = removedNodes
    .map((change) => baseNode(change.node))
    .filter((node): node is GraphNode => node !== undefined);

  const nodes = [...kept, ...gone];
  const nodeIds = nodes.map((_, i) => reviewNodeId(i));
  const display: Graph = { ...graph, nodes };

  const idOf = (name: string, removed: boolean) => {
    const index = removed
      ? kept.length + gone.findIndex((node) => (node.name ?? '') === name)
      : kept.findIndex((node) => (node.name ?? '') === name);
    return index < 0 || index >= nodes.length ? undefined : nodeIds[index];
  };

  const nodeChanges: Record<NodeId, Change> = {};
  for (const change of diff.nodes) {
    const id = idOf(change.node, change.change === 'removed');
    if (id) nodeChanges[id] = change.change;
  }
  const edgeChanges: Record<string, Change> = {};
  for (const change of diff.edges) {
    const id = idOf(change.node, removedNames.has(change.node));
    if (id) edgeChanges[edgeKey(id, change.function)] = change.change;
  }

  return {
    graph: display,
    nodeIds,
    changes: { nodes: nodeChanges, edges: edgeChanges },
    // A card that only moved carries no mark: the Changes tab lists the move once.
    layout: place(display, diff.nodes, { ...layout, ...proposal.layout }),
  };
}

// Positions for the review graph's nodes, keeping every position in `layout`.
function place(graph: Graph, changes: NodeChange[], layout: Layout): Layout {
  const positions: Layout = { ...layout };
  for (const change of changes) {
    if (change.renamed_from && !positions[change.node] && layout[change.renamed_from]) {
      positions[change.node] = layout[change.renamed_from];
    }
  }
  const nodes = nodesOf(graph);
  const name = (node: GraphNode) => node.name ?? '';
  // An agent built from nothing has no positions to keep: dagre lays it all out.
  if (!nodes.some((node) => positions[name(node)])) return autoLayout(graph, layout);

  const taken = (): Position[] => Object.values(positions);
  let missing = nodes.filter((node) => !positions[name(node)]);
  // A new node may lead to another new node; each pass places those whose source is placed.
  while (missing.length > 0) {
    const before = missing.length;
    for (const node of missing) {
      const source = nodes.find(
        (other) =>
          positions[name(other)] && edgesOf(other).some((edge) => edge.target === name(node)),
      );
      if (!source) continue;
      const from = positions[name(source)];
      const center = { x: from.x + COLUMN + CARD.width / 2, y: from.y + CARD.height / 2 };
      positions[name(node)] = freeSpot(center, taken());
    }
    missing = missing.filter((node) => !positions[name(node)]);
    // Nodes nothing leads to go right of everything else.
    if (missing.length === before) {
      const right = Math.max(...taken().map((p) => p.x));
      const top = Math.min(...taken().map((p) => p.y));
      const [first] = missing;
      positions[name(first)] = freeSpot(
        { x: right + COLUMN + CARD.width / 2, y: top + CARD.height / 2 },
        taken(),
      );
      missing = missing.slice(1);
    }
  }
  // The Start and End markers, if the draft had no positions for them.
  return autoLayout(graph, positions);
}
