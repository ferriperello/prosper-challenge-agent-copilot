import scheduler from '../../../../backend/example_flow.json';
import { useEditorStore } from './editor.store';
import { edgesOf, type Graph, type Issue, nodesOf, START } from './editor.types';

const store = () => useEditorStore.getState();
const find = (name: string) => nodesOf(store().graph).find((n) => n.name === name);
const node = (name: string) => {
  const found = find(name);
  if (!found) throw new Error(`no node named ${name}`);
  return found;
};
const idOf = (name: string) =>
  store().nodeIds[nodesOf(store().graph).findIndex((n) => n.name === name)];

// The seeded scheduler: greeting -> collect_details -> offer_times -> confirm (end).
const load = (graph: Graph = structuredClone(scheduler) as Graph, layout = {}) =>
  store().load('scheduler', graph, layout, []);

beforeEach(() => load());

describe('load', () => {
  it('gives every node an id and every node and marker a position', () => {
    expect(store().nodeIds).toHaveLength(4);
    expect(new Set(store().nodeIds).size).toBe(4);
    for (const key of [START, '__end', 'greeting', 'collect_details', 'offer_times', 'confirm']) {
      expect(store().layout[key]).toEqual({ x: expect.any(Number), y: expect.any(Number) });
    }
  });

  it('lays the scheduler out left to right, one node per column', () => {
    const { layout } = store();
    const order = [START, 'greeting', 'collect_details', 'offer_times', 'confirm', '__end'];
    const xs = order.map((key) => layout[key].x);
    expect(xs).toEqual([...xs].sort((a, b) => a - b));
    expect(new Set(xs).size).toBe(order.length);
  });

  it('puts the branches of one node in the same column, and their merge after them', () => {
    // A triage node with two ways out that meet again at confirm.
    const graph: Graph = {
      name: 'Prosper Triage',
      initial_node: 'triage',
      nodes: [
        {
          name: 'triage',
          edges: [
            {
              function: 'go_to_booking',
              description: 'The caller wants a new appointment.',
              target: 'booking',
            },
            {
              function: 'go_to_billing',
              description: 'The caller has a billing question.',
              target: 'billing',
            },
          ],
        },
        {
          name: 'booking',
          edges: [{ function: 'go_to_confirm', description: 'Booked.', target: 'confirm' }],
        },
        {
          name: 'billing',
          edges: [{ function: 'go_to_confirm', description: 'Answered.', target: 'confirm' }],
        },
        { name: 'confirm', end: true },
      ],
    };
    load(graph);
    const { layout } = store();

    expect(layout.booking.x).toBe(layout.billing.x);
    expect(layout.booking.y).not.toBe(layout.billing.y);
    expect(layout.confirm.x).toBeGreaterThan(layout.booking.x);
  });

  it('keeps stored positions', () => {
    load(structuredClone(scheduler) as Graph, { greeting: { x: 500, y: 20 } });
    expect(store().layout.greeting).toEqual({ x: 500, y: 20 });
  });
});

describe('renameNode', () => {
  it('follows into edge targets, the initial node and the layout', () => {
    const id = idOf('greeting');
    const position = store().layout.greeting;
    store().select({ kind: 'node', id });

    store().renameNode(id, 'welcome');

    expect(find('welcome')).toBeDefined();
    expect(store().graph.initial_node).toBe('welcome');
    expect(store().layout.welcome).toBe(position);
    expect(store().layout.greeting).toBeUndefined();
    expect(store().selection).toEqual({ kind: 'node', id });
    expect(store().nodeIds[0]).toBe(id);
  });

  it('renames the targets of edges into the node', () => {
    store().renameNode(idOf('offer_times'), 'pick_slot');
    expect(edgesOf(node('collect_details'))[0].target).toBe('pick_slot');
  });

  it('leaves untouched nodes as the same objects', () => {
    const confirm = node('confirm');
    store().renameNode(idOf('greeting'), 'welcome');
    expect(node('confirm')).toBe(confirm);
  });

  it("doesn't move references when another node shares the old name", () => {
    const graph = structuredClone(scheduler) as Graph;
    nodesOf(graph).push({ name: 'confirm', task_messages: [] });
    load(graph);
    const second = store().nodeIds[4];

    store().renameNode(second, 'goodbye');

    expect(edgesOf(node('offer_times'))[0].target).toBe('confirm');
    expect(store().layout.confirm).toBeDefined();
    expect(store().layout.goodbye).toBeDefined();
  });
});

describe('names stay unique', () => {
  it('refuses to rename a node to a name another node has', () => {
    const before = store().graph;
    expect(store().renameNode(idOf('offer_times'), 'confirm')).toBe(false);
    expect(store().graph).toBe(before);
  });

  it('refuses a function another edge of the node has, empty included', () => {
    const source = idOf('greeting');
    store().connect(source, idOf('confirm'));
    const before = store().graph;

    expect(store().updateEdge(source, 'go_to_confirm', { function: 'choose_intent' })).toBe(false);
    expect(store().graph).toBe(before);

    expect(store().updateEdge(source, 'choose_intent', { function: '' })).toBe(true);
    expect(store().updateEdge(source, 'go_to_confirm', { function: undefined })).toBe(false);
  });
});

describe('deleteNode', () => {
  it('removes the edges into it, its position and its selection', () => {
    const id = idOf('confirm');
    store().select({ kind: 'node', id });

    store().deleteNode(id);

    expect(find('confirm')).toBeUndefined();
    expect(edgesOf(node('offer_times'))).toHaveLength(0);
    expect(store().layout.confirm).toBeUndefined();
    expect(store().nodeIds).toHaveLength(3);
    expect(store().selection).toBeNull();
  });
});

describe('connect', () => {
  it('names the edge after its target, leaves the condition empty, and selects it', () => {
    const source = idOf('confirm');
    store().connect(source, idOf('greeting'));

    expect(edgesOf(node('confirm'))).toEqual([
      { function: 'go_to_greeting', description: '', target: 'greeting' },
    ]);
    expect(store().selection).toEqual({ kind: 'edge', source, function: 'go_to_greeting' });
  });

  it('keeps function names unique among edges and tools', () => {
    const graph = structuredClone(scheduler) as Graph;
    const confirm = nodesOf(graph)[3];
    confirm.tools = ['go_to_greeting'];
    load(graph);

    store().connect(idOf('confirm'), idOf('greeting'));
    store().connect(idOf('confirm'), idOf('greeting'));

    expect(edgesOf(node('confirm')).map((e) => e.function)).toEqual([
      'go_to_greeting_2',
      'go_to_greeting_3',
    ]);
  });
});

describe('edges', () => {
  it('keeps a renamed function selected', () => {
    const source = idOf('greeting');
    store().select({ kind: 'edge', source, function: 'choose_intent' });

    store().updateEdge(source, 'choose_intent', { function: 'pick_intent' });

    expect(edgesOf(node('greeting'))[0].function).toBe('pick_intent');
    expect(store().selection).toEqual({ kind: 'edge', source, function: 'pick_intent' });
  });

  it('deletes an edge', () => {
    store().deleteEdge(idOf('greeting'), 'choose_intent');
    expect(edgesOf(node('greeting'))).toHaveLength(0);
  });

  it('names an edge with no function by an empty function', () => {
    const graph = structuredClone(scheduler) as Graph;
    delete edgesOf(nodesOf(graph)[0])[0].function;
    load(graph);
    const source = idOf('greeting');

    store().updateEdge(source, '', { function: 'choose_intent' });
    expect(edgesOf(node('greeting'))[0].function).toBe('choose_intent');

    store().updateEdge(source, 'choose_intent', { function: undefined });
    store().deleteEdge(source, '');
    expect(edgesOf(node('greeting'))).toHaveLength(0);
  });
});

describe('node fields', () => {
  it('sets the initial node and the end flag', () => {
    store().setInitialNode(idOf('collect_details'));
    store().setEnd(idOf('offer_times'), true);
    store().setEnd(idOf('confirm'), false);

    expect(store().graph.initial_node).toBe('collect_details');
    expect(node('offer_times').end).toBe(true);
    expect(node('confirm')).not.toHaveProperty('end');
  });

  it('removes an optional field cleared to undefined', () => {
    store().updateNode(idOf('greeting'), {
      role_message: 'You are Maya, the clinic receptionist.',
    });
    store().updateNode(idOf('greeting'), { role_message: undefined });
    expect(node('greeting')).not.toHaveProperty('role_message');
  });

  it('adds a node where the user looks, clear of other cards, and selects it', () => {
    const { greeting } = store().layout;
    // Asked for right on top of greeting: it lands next to it instead.
    const id = store().addNode({ x: greeting.x + 120, y: greeting.y + 48 });

    expect(node('new_node')).toEqual({
      name: 'new_node',
      task_messages: [{ role: 'developer', content: '' }],
      edges: [],
    });
    const placed = store().layout.new_node;
    expect(Math.abs(placed.x - greeting.x) >= 264 || Math.abs(placed.y - greeting.y) >= 120).toBe(
      true,
    );
    expect(store().selection).toEqual({ kind: 'node', id });
    store().addNode({ x: 0, y: 0 });
    expect(find('new_node_2')).toBeDefined();
  });
});

describe('setGraph', () => {
  it('keeps the ids and selection of nodes whose name still matches', () => {
    const id = idOf('offer_times');
    store().select({ kind: 'node', id });
    const rewritten = structuredClone(scheduler) as Graph;
    nodesOf(rewritten).splice(0, 1);
    rewritten.initial_node = 'collect_details';

    store().setGraph(rewritten);

    expect(idOf('offer_times')).toBe(id);
    expect(store().selection).toEqual({ kind: 'node', id });
  });
});

describe('issues and marks', () => {
  const missingTarget: Issue = {
    severity: 'error',
    message: 'Edge "select_time" goes to "confirmation", which is not a node.',
    node: 'offer_times',
    function: 'select_time',
  };
  const noPrompt: Issue = {
    severity: 'warning',
    message: 'Node has no task message.',
    node: 'confirm',
    function: null,
  };

  it('marks only the errors of a refused Save', () => {
    store().markIssues([missingTarget, noPrompt]);
    expect(store().marks).toEqual([missingTarget]);
  });

  it('keeps a mark while it is still reported, and clears it once fixed', () => {
    store().markIssues([missingTarget]);

    store().setIssues([{ ...missingTarget }, noPrompt]);
    expect(store().marks).toEqual([missingTarget]);
    expect(store().issues).toHaveLength(2);

    store().setIssues([noPrompt]);
    expect(store().marks).toEqual([]);
  });

  it('starts every opened agent without marks', () => {
    store().markIssues([missingTarget]);
    load();
    expect(store().marks).toEqual([]);
  });
});

describe('active node', () => {
  it('follows the call, and clears when the agent is opened again', () => {
    store().setActiveNode('offer_times');
    expect(store().activeNode).toBe('offer_times');
    load();
    expect(store().activeNode).toBeNull();
  });
});
