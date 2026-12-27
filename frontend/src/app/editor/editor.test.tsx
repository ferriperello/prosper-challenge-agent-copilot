import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { AgentDetail, AgentGraph, ToolInfo } from 'client/types.gen';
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

    const name = await screen.findByLabelText('Name');
    await userEvent.clear(name);
    await userEvent.type(name, 'pick_slot{Enter}');

    expect(await screen.findByText('pick_slot')).toBeInTheDocument();
    const collect = nodesOf(useEditorStore.getState().graph).find(
      (n) => n.name === 'collect_details',
    );
    expect(edgesOf(collect ?? {})[0].target).toBe('pick_slot');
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
});
