import type { EdgeChange, NodeChange, ProposalView } from 'client/types.gen';
import { END, edgeKey, type NodeId, nodesOf, type Selection, START } from '../editor/editor.types';
import { fieldLabel } from './field-diff';
import type { ReviewGraph } from './review';

// One row of the Changes tab: what changed, in words, and what selecting it opens.
export interface ChangeRow {
  key: string;
  text: string;
  change: 'added' | 'removed' | 'changed';
  selection: Selection;
}

const fields = (change: NodeChange | EdgeChange) =>
  (change.fields ?? []).map((f) => fieldLabel(f.field).toLowerCase()).join(', ');

// The review node shown for a node the diff names: the removed one, or the one that stays.
export function reviewNodeOf(review: ReviewGraph, name: string, removed: boolean): NodeId | null {
  const index = nodesOf(review.graph).findIndex(
    (node, i) =>
      (node.name ?? '') === name &&
      (review.changes.nodes[review.nodeIds[i]] === 'removed') === removed,
  );
  return index === -1 ? null : review.nodeIds[index];
}

// The proposal's changes as rows: the agent's fields, then nodes, then edges, then the
// cards it moved on the canvas, as one row.
export function changeRows(proposal: ProposalView, review: ReviewGraph): ChangeRow[] {
  const { diff } = proposal;
  const removedNodes = new Set(
    (diff.nodes ?? []).filter((n) => n.change === 'removed').map((n) => n.node),
  );
  const agent = (diff.agent ?? []).map(
    (f): ChangeRow => ({
      key: `agent/${f.field}`,
      text: `Agent: ${fieldLabel(f.field).toLowerCase()} changed`,
      change: 'changed',
      selection: null,
    }),
  );
  const nodes = (diff.nodes ?? []).map((n): ChangeRow => {
    const id = reviewNodeOf(review, n.node, n.change === 'removed');
    const what =
      n.change !== 'changed'
        ? `Node \`${n.node}\` ${n.change}`
        : [
            n.renamed_from && `\`${n.renamed_from}\` renamed to \`${n.node}\``,
            fields(n) && `\`${n.node}\`: ${fields(n)} changed`,
          ]
            .filter(Boolean)
            .join('; ');
    return {
      key: `node/${n.change}/${n.node}`,
      text: what,
      change: n.change,
      selection: id ? { kind: 'node', id } : null,
    };
  });
  const edges = (diff.edges ?? []).map((e): ChangeRow => {
    const id = reviewNodeOf(review, e.node, removedNodes.has(e.node));
    const what =
      e.change !== 'changed'
        ? `Edge \`${e.function}\` in \`${e.node}\` ${e.change}`
        : [
            e.renamed_from && `Edge \`${e.renamed_from}\` renamed to \`${e.function}\``,
            fields(e) && `Edge \`${e.function}\` in \`${e.node}\`: ${fields(e)} changed`,
          ]
            .filter(Boolean)
            .join('; ');
    return {
      key: `edge/${e.change}/${e.node}/${e.function}`,
      text: what,
      change: e.change,
      selection:
        id && review.changes.edges[edgeKey(id, e.function)]
          ? { kind: 'edge', source: id, function: e.function }
          : id
            ? { kind: 'node', id }
            : null,
    };
  });
  // The Start and End markers can move too, but only cards count.
  const moved = Object.keys(proposal.layout).filter((key) => key !== START && key !== END).length;
  const layout: ChangeRow[] =
    moved === 0
      ? []
      : [
          {
            key: 'layout',
            text: `Layout: ${moved} ${moved === 1 ? 'card' : 'cards'} moved`,
            change: 'changed',
            selection: null,
          },
        ];
  return [...agent, ...nodes, ...edges, ...layout];
}

// A scenario's latest result on the proposal, with the stored run it came from.
export interface ProposalResult {
  id: string;
  name: string;
  score: string;
  passed: boolean;
  run_id?: string;
}

export const proposalResults = (proposal: ProposalView): ProposalResult[] =>
  Object.values(proposal.results) as ProposalResult[];
