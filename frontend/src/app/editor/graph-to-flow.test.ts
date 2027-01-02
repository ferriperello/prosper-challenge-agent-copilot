import { seededFunnel } from 'app/calls/calls.mock';
import scheduler from '../../../../backend/example_flow.json';
import { ownEdges } from './canvas';
import { END, type Graph, type Issue, nodesOf, START } from './editor.types';
import {
  EDGE_COLOR,
  edgeWidth,
  type FlowInput,
  type FlowNodeCache,
  toFlowEdges,
  toFlowNodes,
} from './graph-to-flow';
import { autoLayout } from './layout';

const graph = scheduler as Graph;
const nodeIds = ['n1', 'n2', 'n3', 'n4'];
const input = (overrides: Partial<FlowInput> = {}): FlowInput => ({
  graph,
  nodeIds,
  layout: autoLayout(graph, {}),
  selection: null,
  marks: [],
  activeNode: null,
  traffic: null,
  ...overrides,
});

describe('toFlowNodes', () => {
  it('adds a Start marker and one End marker around the cards', () => {
    const nodes = toFlowNodes(input(), new Map(), new Map());
    expect(nodes.map((n) => n.id)).toEqual([START, ...nodeIds, END]);
  });

  it('reuses the node objects of unchanged cards', () => {
    const cache: FlowNodeCache = new Map();
    const before = toFlowNodes(input(), new Map(), cache);
    const after = toFlowNodes(input({ selection: { kind: 'node', id: 'n2' } }), new Map(), cache);

    expect(after[1]).toBe(before[1]);
    expect(after[2]).not.toBe(before[2]);
    expect(after[2].selected).toBe(true);
  });

  it('draws cards with the same name apart', () => {
    const twin = structuredClone(graph);
    nodesOf(twin).push({ name: 'confirm' });
    const layout = autoLayout(twin, {});
    const nodes = toFlowNodes(
      input({ graph: twin, nodeIds: [...nodeIds, 'n5'], layout }),
      new Map(),
      new Map(),
    );

    expect(nodes[5].position.y).toBeGreaterThan(nodes[4].position.y);
  });

  it('marks the nodes a refused Save reported', () => {
    const marks: Issue[] = [
      {
        severity: 'error',
        message: 'Edge target names no node.',
        node: 'offer_times',
        function: null,
      },
    ];
    const nodes = toFlowNodes(input({ marks }), new Map(), new Map());
    expect(nodes.find((n) => n.id === 'n3')?.data).toMatchObject({ marked: true });
  });

  it('marks the card for an issue about one of its tools, not about an edge', () => {
    const issue = (fn: string): Issue => ({
      severity: 'error',
      message: `Unknown function ${fn}.`,
      node: 'offer_times',
      function: fn,
    });
    const card = (marks: Issue[]) =>
      toFlowNodes(input({ marks }), new Map(), new Map()).find((n) => n.id === 'n3')?.data;

    expect(card([issue('book_slot')])).toMatchObject({ marked: true });
    expect(card([issue('select_time')])).toMatchObject({ marked: false });
  });

  it('shows no traffic while the calls overlay is off', () => {
    const nodes = toFlowNodes(input(), new Map(), new Map());
    expect(nodes.find((n) => n.id === 'n1')?.data).toMatchObject({ traffic: null });
  });

  it("counts the calls that reached each card, and those that ended where they shouldn't", () => {
    const nodes = toFlowNodes(input({ traffic: seededFunnel }), new Map(), new Map());
    const traffic = (id: string) => nodes.find((n) => n.id === id)?.data;

    expect(traffic('n1')).toMatchObject({ traffic: { calls: 12, endedHere: 1 } });
    expect(traffic('n2')).toMatchObject({ traffic: { calls: 11, endedHere: 0 } });
    expect(traffic('n3')).toMatchObject({ traffic: { calls: 11, endedHere: 6 } });
    // confirm ends the call, so calls ending there aren't stranded.
    expect(traffic('n4')).toMatchObject({ traffic: { calls: 5, endedHere: 0 } });
  });

  it('builds a new card object when its traffic changes', () => {
    const cache: FlowNodeCache = new Map();
    const before = toFlowNodes(input(), new Map(), cache);
    const after = toFlowNodes(input({ traffic: seededFunnel }), new Map(), cache);
    expect(after[1]).not.toBe(before[1]);
  });
});

describe('toFlowEdges', () => {
  it('labels edges with their condition and links the markers', () => {
    const edges = toFlowEdges(graph, nodeIds, null, []);
    expect(edges.map((e) => [e.source, e.target])).toEqual([
      [START, 'n1'],
      ['n1', 'n2'],
      ['n2', 'n3'],
      ['n3', 'n4'],
      ['n4', END],
    ]);
    expect(edges[1].label).toBe('Record what the caller wants to do once they say it.');
    // The marker edges are drawn in the same colour as the edges between cards.
    expect(edges[0].style).toEqual({ stroke: EDGE_COLOR, strokeWidth: 2 });
    expect(edges[4].style).toEqual({ stroke: EDGE_COLOR, strokeWidth: 2 });
  });

  it('marks the edge an issue names by its node and function', () => {
    const marks: Issue[] = [
      {
        severity: 'error',
        message: 'Field "date" has no description.',
        node: 'offer_times',
        function: 'select_time',
      },
    ];
    const edges = toFlowEdges(graph, nodeIds, null, marks);
    expect(edges.filter((e) => e.data?.marked).map((e) => [e.source, e.target])).toEqual([
      ['n3', 'n4'],
    ]);
  });

  it('skips an edge whose target names no node', () => {
    const broken = structuredClone(graph);
    nodesOf(broken)[0].edges = [
      { function: 'go_to_billing', description: 'Billing questions.', target: 'billing' },
    ];
    expect(
      toFlowEdges(broken, nodeIds, null, []).some((e) => e.source === 'n1' && e.target !== 'n1'),
    ).toBe(false);
  });

  it("carries each edge's call count and share with the overlay on", () => {
    const edges = toFlowEdges(graph, nodeIds, null, [], seededFunnel);
    expect(edges.map((e) => e.data?.traffic)).toEqual([
      { count: 12, share: 1 },
      { count: 11, share: 11 / 12 },
      { count: 11, share: 11 / 12 },
      { count: 5, share: 5 / 12 },
      { count: 5, share: 5 / 12 },
    ]);
  });

  it('counts an edge no call took as zero', () => {
    const funnel = {
      ...seededFunnel,
      steps: { 'greeting → collect_details': 11, 'collect_details → offer_times': 11 },
    };
    const edges = toFlowEdges(graph, nodeIds, null, [], funnel);
    expect(edges[3].data?.traffic).toEqual({ count: 0, share: 0 });
  });

  it('widens edges with their share of calls', () => {
    expect(edgeWidth(null)).toBe(2);
    expect(edgeWidth({ count: 0, share: 0 })).toBe(2);
    expect(edgeWidth({ count: 12, share: 1 })).toBe(10);
  });
});

describe('ownEdges', () => {
  it('keeps only the edges that a delete removes for themselves, not those of a deleted card', () => {
    const edges = [
      { id: 'n1:a', source: 'n1', target: 'n2' },
      { id: 'n3:b', source: 'n3', target: 'n2' },
      { id: 'n3:c', source: 'n3', target: 'n4' },
    ];
    expect(ownEdges(edges, [{ id: 'n2' }]).map((e) => e.id)).toEqual(['n3:c']);
  });
});
