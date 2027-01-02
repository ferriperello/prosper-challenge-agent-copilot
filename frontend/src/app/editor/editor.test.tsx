import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { callsHandlers } from 'app/calls/calls.mock';
import type { AgentDetail, AgentGraph, IssueModel, ToolInfo } from 'client/types.gen';
import { HttpResponse, http } from 'msw';
import { renderApp } from 'tests/render-app';
import { server } from 'tests/setup';
import scheduler from '../../../../backend/example_flow.json';
import { useEditorStore } from './editor.store';
import { edgesOf, nodesOf } from './editor.types';

const api = 'http://localhost:7860';
const detail: AgentDetail = {
  id: 'scheduler',
  graph: structuredClone(scheduler) as AgentGraph,
  layout: {},
  versions: [1],
  issues: [],
};
const tools: ToolInfo[] = [
  {
    name: 'check_availability',
    description: 'List free appointment slots.',
    properties: {},
    required: [],
  },
  {
    name: 'book_slot',
    description: 'Book a free slot for the caller.',
    properties: {},
    required: [],
  },
];

beforeEach(() => {
  server.use(
    http.get(`${api}/agents/scheduler`, () => HttpResponse.json(detail)),
    http.get(`${api}/tools`, () => HttpResponse.json(tools)),
    http.put(`${api}/agents/scheduler/draft`, () => HttpResponse.json({ issues: [] })),
    http.post(`${api}/agents/validate`, () => HttpResponse.json({ issues: [] })),
  );
});

describe('editor', () => {
  it('draws a card per node, between Start and End', async () => {
    renderApp('/agents/scheduler');

    for (const name of ['greeting', 'collect_details', 'offer_times', 'confirm', 'Start', 'End']) {
      expect(await screen.findByText(name)).toBeInTheDocument();
    }
  });

  it('shows the agent fields with nothing selected', async () => {
    renderApp('/agents/scheduler');
    expect(await screen.findByLabelText('Persona')).toHaveValue(scheduler.persona);
  });

  it('renames a node from the panel, keeping the edge into it', async () => {
    renderApp('/agents/scheduler');
    // A plain click: a full mouse sequence starts React Flow's drag, which needs a real window.
    fireEvent.click(await screen.findByText('offer_times'));

    const name = await screen.findByRole('textbox', { name: 'Name' });
    await userEvent.clear(name);
    await userEvent.type(name, 'pick_slot{Enter}');

    expect(await screen.findByText('pick_slot')).toBeInTheDocument();
    const collect = nodesOf(useEditorStore.getState().graph).find(
      (n) => n.name === 'collect_details',
    );
    expect(edgesOf(collect ?? {})[0].target).toBe('pick_slot');
  });

  it('refuses a name another node has, and says why', async () => {
    renderApp('/agents/scheduler');
    fireEvent.click(await screen.findByText('offer_times'));

    const name = await screen.findByRole('textbox', { name: 'Name' });
    await userEvent.clear(name);
    await userEvent.type(name, 'confirm{Enter}');

    expect(await screen.findByText('Another node already has this name.')).toBeInTheDocument();
    expect(name).toHaveValue('offer_times');
    expect(nodesOf(useEditorStore.getState().graph).map((n) => n.name)).toContain('offer_times');
  });

  it('lists a node’s task messages and tools', async () => {
    renderApp('/agents/scheduler');
    // A plain click: a full mouse sequence starts React Flow's drag, which needs a real window.
    fireEvent.click(await screen.findByText('offer_times'));

    expect(await screen.findAllByLabelText('Content')).toHaveLength(1);
    const toolsField = screen
      .getByLabelText('Tools')
      .closest('.MuiAutocomplete-root') as HTMLElement;
    expect(within(toolsField).getByText('check_availability')).toBeInTheDocument();
    expect(within(toolsField).getByText('book_slot')).toBeInTheDocument();
  });

  it('marks the faulty card when Save is refused, and lists the issue', async () => {
    const issue: IssueModel = {
      severity: 'error',
      message: 'Node "offer_times" has no task message.',
      node: 'offer_times',
      function: null,
    };
    server.use(
      http.post(`${api}/agents/scheduler/versions`, () =>
        HttpResponse.json({ issues: [issue] }, { status: 422 }),
      ),
    );
    renderApp('/agents/scheduler');

    await userEvent.click(await screen.findByRole('button', { name: 'Save version' }));

    expect(await screen.findByText('Fix the marked errors to save.')).toBeInTheDocument();
    expect(screen.getByText('1 error')).toBeInTheDocument();
    expect(useEditorStore.getState().marks).toEqual([issue]);

    // Clicking the issue selects its node, and the side panel shows it.
    await userEvent.click(screen.getByText(issue.message));
    expect(await screen.findByRole('textbox', { name: 'Name' })).toHaveValue('offer_times');
  });

  it('shows the saved version number', async () => {
    server.use(
      http.post(`${api}/agents/scheduler/versions`, () =>
        HttpResponse.json({ version: 2 }, { status: 201 }),
      ),
    );
    renderApp('/agents/scheduler');

    await userEvent.click(await screen.findByRole('button', { name: 'Save version' }));
    expect(await screen.findByText('Saved as version 2.')).toBeInTheDocument();
    expect(screen.getByText('All changes saved')).toBeInTheDocument();
  });

  it('marks the fields the validator requires with an asterisk', async () => {
    renderApp('/agents/scheduler');
    const name = await screen.findByRole('textbox', { name: 'Name' });
    expect(name).toBeRequired();
    expect(screen.getByRole('textbox', { name: 'Persona' })).not.toBeRequired();
    expect(document.querySelector(`label[for="${name.id}"]`)).toHaveTextContent(/\*$/);
  });

  it('selects an unnamed node from its issue', async () => {
    const unnamed = structuredClone(detail);
    nodesOf(unnamed.graph)[3].name = '';
    const issue: IssueModel = {
      severity: 'error',
      message: "Node 4 has no 'name'.",
      node: '',
      function: null,
    };
    server.use(
      http.get(`${api}/agents/scheduler`, () => HttpResponse.json({ ...unnamed, issues: [issue] })),
    );
    renderApp('/agents/scheduler');

    await userEvent.click(await screen.findByText(issue.message));
    const { selection, nodeIds } = useEditorStore.getState();
    expect(selection).toEqual({ kind: 'node', id: nodeIds[3] });
    expect(await screen.findByRole('textbox', { name: 'Name' })).toHaveValue('');
  });

  it('selects an edge with no function from its issue, not its node', async () => {
    const nameless = structuredClone(detail);
    const collect = nodesOf(nameless.graph)[1];
    delete edgesOf(collect)[0].function;
    const issue: IssueModel = {
      severity: 'error',
      message: "'edge 1' in 'collect_details' has no 'function'.",
      node: 'collect_details',
      function: '',
    };
    server.use(
      http.get(`${api}/agents/scheduler`, () =>
        HttpResponse.json({ ...nameless, issues: [issue] }),
      ),
    );
    renderApp('/agents/scheduler');

    await userEvent.click(await screen.findByText(issue.message));
    const { selection, nodeIds } = useEditorStore.getState();
    expect(selection).toEqual({ kind: 'edge', source: nodeIds[1], function: '' });
    expect(await screen.findByRole('textbox', { name: 'Function' })).toHaveValue('');
  });
});

describe('calls overlay', () => {
  it("shows the current version's traffic on cards and edges", async () => {
    server.use(...callsHandlers());
    const user = userEvent.setup();
    renderApp('/agents/scheduler');

    await user.click(await screen.findByLabelText('Show calls'));

    expect(await screen.findByText('12 calls on v1')).toBeInTheDocument();
    expect(screen.getByText('6 ended here')).toBeInTheDocument();
    expect(screen.getByText('5 calls')).toBeInTheDocument();
    // A single saved version leaves nothing to compare with.
    expect(screen.queryByRole('button', { name: /previous/ })).not.toBeInTheDocument();
  });

  it('switches between the current version and the previous one', async () => {
    server.use(
      http.get(`${api}/agents/scheduler`, () => HttpResponse.json({ ...detail, versions: [1, 2] })),
      ...callsHandlers(),
    );
    const user = userEvent.setup();
    renderApp('/agents/scheduler');

    await user.click(await screen.findByLabelText('Show calls'));
    expect(await screen.findByText('No calls on v2 yet')).toBeInTheDocument();
    expect(screen.queryByText('6 ended here')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'v1 · previous' }));
    expect(await screen.findByText('12 calls on v1')).toBeInTheDocument();
    expect(screen.getByText('6 ended here')).toBeInTheDocument();
  });

  it('hides the traffic when switched off', async () => {
    server.use(...callsHandlers());
    const user = userEvent.setup();
    renderApp('/agents/scheduler');

    await user.click(await screen.findByLabelText('Show calls'));
    await screen.findByText('6 ended here');
    await user.click(screen.getByLabelText('Show calls'));
    expect(screen.queryByText('6 ended here')).not.toBeInTheDocument();
  });
});
