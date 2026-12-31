import type { AgentGraph, EdgeModel, IssueModel, NodeModel, Position } from 'client/types.gen';

// The agent in our own format, as the backend stores it. The store edits this,
// never React Flow's nodes and edges, which are derived from it.
export type Graph = AgentGraph;
export type GraphNode = NodeModel;
export type GraphEdge = EdgeModel;
export type Issue = IssueModel;
export type { Position };

// Positions by node name, plus the Start and End markers.
export type Layout = Record<string, Position>;
export const START = '__start';
export const END = '__end';
export type MarkerKey = typeof START | typeof END;

// Each node gets a client-only id, stable across renames, kept next to the graph
// and never saved: a stored draft may hold duplicate or empty names.
export type NodeId = string;

// How a Copilot proposal changes a node or an edge, while it's reviewed.
export type Change = 'added' | 'removed' | 'changed';
// The changes the canvas marks: by node id, and by `edgeKey` for edges.
export interface ChangeMarks {
  nodes: Record<NodeId, Change>;
  edges: Record<string, Change>;
}
export const edgeKey = (nodeId: NodeId, fn: string) => `${nodeId}/${fn}`;

export type Selection =
  { kind: 'node'; id: NodeId } | { kind: 'edge'; source: NodeId; function: string } | null;

// The graph's lists, with the defaults the format allows when a key is absent.
export const nodesOf = (graph: Graph): GraphNode[] => graph.nodes ?? [];
export const edgesOf = (node: GraphNode): GraphEdge[] => node.edges ?? [];
// An edge's function name, or '' when it has none: how selections, marks and issues name
// an edge, as they name an unnamed node ''.
export const functionOf = (edge: GraphEdge): string => edge.function ?? '';
