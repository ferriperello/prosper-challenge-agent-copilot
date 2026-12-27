import scheduler from '../../../../backend/example_flow.json';
import { END, type Graph, type Issue, nodesOf, START } from './editor.types';
import {
  EDGE_COLOR,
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
});

describe('toFlowEdges', () => {
  it('labels edges with their condition and links the markers', () => {
    const edges = toFlowEdges(graph, nodeIds, null);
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

  it('skips an edge whose target names no node', () => {
    const broken = structuredClone(graph);
    nodesOf(broken)[0].edges = [
      { function: 'go_to_billing', description: 'Billing questions.', target: 'billing' },
    ];
    expect(
      toFlowEdges(broken, nodeIds, null).some((e) => e.source === 'n1' && e.target !== 'n1'),
    ).toBe(false);
  });
});
