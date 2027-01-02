import type { AgentGraph, ProposalView } from 'client/types.gen';
import { edgeKey, type Layout, nodesOf } from '../editor/editor.types';
import { autoLayout, CARD } from '../editor/layout';
import { changeRows } from './changes';
import { base, proposal } from './proposal.mock';
import { reviewGraph } from './review';

// The draft's layout: every node and marker placed, as the editor holds it.
const layout: Layout = autoLayout(base, {});

const idOf = (review: ReturnType<typeof reviewGraph>, name: string) =>
  review.nodeIds[nodesOf(review.graph).findIndex((n) => n.name === name)];

describe('review graph', () => {
  it('marks each changed, added and renamed node and edge', () => {
    const review = reviewGraph(proposal, layout);

    expect(review.changes.nodes[idOf(review, 'offer_times')]).toBe('changed');
    expect(review.changes.nodes[idOf(review, 'collect_patient')]).toBe('changed');
    expect(review.changes.nodes[idOf(review, 'find_booking')]).toBe('added');
    expect(review.changes.nodes[idOf(review, 'greeting')]).toBeUndefined();
    expect(review.changes.edges[edgeKey(idOf(review, 'greeting'), 'go_to_find_booking')]).toBe(
      'added',
    );
  });

  it('keeps every known card where it was, and a renamed one where its old name was', () => {
    const review = reviewGraph(proposal, layout);

    for (const name of ['greeting', 'offer_times', 'confirm']) {
      expect(review.layout[name]).toEqual(layout[name]);
    }
    expect(review.layout.collect_patient).toEqual(layout.collect_details);
  });

  it('puts a new node beside the node leading to it, clear of the others', () => {
    const review = reviewGraph(proposal, layout);
    const placed = review.layout.find_booking;

    expect(placed.x).toBeGreaterThan(layout.greeting.x);
    for (const name of ['greeting', 'collect_details', 'offer_times', 'confirm']) {
      const other = layout[name];
      const apart =
        Math.abs(other.x - placed.x) >= CARD.width || Math.abs(other.y - placed.y) >= CARD.height;
      expect(apart).toBe(true);
    }
  });

  it('draws removed nodes and edges, marked removed', () => {
    const graph = structuredClone(base) as AgentGraph;
    graph.nodes = (graph.nodes ?? []).filter((n) => n.name !== 'confirm');
    const offer = (graph.nodes ?? []).find((n) => n.name === 'offer_times');
    if (offer) offer.edges = [];
    const removing: ProposalView = {
      ...proposal,
      graph,
      diff: {
        agent: [],
        nodes: [{ node: 'confirm', change: 'removed', fields: [] }],
        edges: [{ node: 'offer_times', function: 'select_time', change: 'removed', fields: [] }],
      },
    };
    const review = reviewGraph(removing, layout);

    expect(nodesOf(review.graph).map((n) => n.name)).toContain('confirm');
    expect(review.changes.nodes[idOf(review, 'confirm')]).toBe('removed');
    const offerId = idOf(review, 'offer_times');
    expect(review.changes.edges[edgeKey(offerId, 'select_time')]).toBe('removed');
    expect(nodesOf(review.graph).find((n) => n.name === 'offer_times')?.edges).toHaveLength(1);
  });

  it('puts a card the Copilot moved at its new place, with no mark', () => {
    const moved = { x: 0, y: 528 };
    const review = reviewGraph({ ...proposal, layout: { greeting: moved } }, layout);

    expect(review.layout.greeting).toEqual(moved);
    expect(review.changes.nodes[idOf(review, 'greeting')]).toBeUndefined();
    expect(review.layout.confirm).toEqual(layout.confirm);
  });

  it('lays out an agent built from nothing', () => {
    const review = reviewGraph({ ...proposal, base: { name: 'New', nodes: [] } }, {});
    for (const node of nodesOf(review.graph)) expect(review.layout[node.name ?? '']).toBeDefined();
  });
});

describe('change rows', () => {
  it('say what changed, and select it', () => {
    const review = reviewGraph(proposal, layout);
    const rows = changeRows(proposal, review);

    expect(rows.map((r) => r.text)).toEqual([
      '`collect_details` renamed to `collect_patient`',
      '`offer_times`: task messages changed',
      'Node `find_booking` added',
      'Edge `go_to_find_booking` in `greeting` added',
    ]);
    expect(rows[1].selection).toEqual({ kind: 'node', id: idOf(review, 'offer_times') });
    expect(rows[3].selection).toEqual({
      kind: 'edge',
      source: idOf(review, 'greeting'),
      function: 'go_to_find_booking',
    });
  });

  it('list the cards the Copilot moved as one row', () => {
    const moving: ProposalView = {
      ...proposal,
      layout: {
        greeting: { x: 0, y: 0 },
        confirm: { x: 320, y: 0 },
        __start: { x: -248, y: 30 },
      },
    };
    const rows = changeRows(moving, reviewGraph(moving, layout));

    expect(rows.at(-1)).toMatchObject({ text: 'Layout: 2 cards moved', selection: null });
  });
});
