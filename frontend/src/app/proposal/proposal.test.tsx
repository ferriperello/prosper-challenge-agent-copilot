import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEditorStore } from 'app/editor';
import type { AgentDetail, ConversationView } from 'client/types.gen';
import { HttpResponse, http } from 'msw';
import { renderApp } from 'tests/render-app';
import { server } from 'tests/setup';
import { copilotHandlers, emptyConversation, question } from '../copilot/copilot.mock';
import { emit, type Source, stubEventSource } from '../copilot/event-source.mock';
import { nodesOf } from '../editor/editor.types';
import { scenariosHandlers } from '../scenarios/scenarios.mock';
import { base, MOVE_ON_TEXT, proposal, proposed } from './proposal.mock';

const api = 'http://localhost:7860';
const detail: AgentDetail = {
  id: 'scheduler',
  graph: structuredClone(base),
  layout: {},
  versions: [1],
  issues: [],
};

let sources: Source[];
// How many times the editor loaded the conversation.
let loads: number;

beforeEach(() => {
  sources = stubEventSource();
  loads = 0;
  server.use(
    http.get(`${api}/agents/scheduler`, () => HttpResponse.json(detail)),
    http.get(`${api}/tools`, () => HttpResponse.json([])),
    http.put(`${api}/agents/scheduler/draft`, () => HttpResponse.json({ issues: [] })),
    http.post(`${api}/agents/validate`, () => HttpResponse.json({ issues: [] })),
  );
  server.events.on('request:start', ({ request }) => {
    if (request.method === 'GET' && request.url.endsWith('/agents/scheduler/copilot')) loads += 1;
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  server.events.removeAllListeners();
});

const open = (conversation: ConversationView) => {
  server.use(...copilotHandlers(conversation));
  return renderApp('/agents/scheduler');
};

const bar = () => screen.findByRole('region', { name: 'Proposal review' });
const draftNames = () => nodesOf(useEditorStore.getState().graph).map((n) => n.name);

describe('proposal review', () => {
  it('shows the proposal on a locked canvas, with what it changes and how it tested', async () => {
    open(proposed);

    expect(
      within(await bar()).getByText('Copilot proposal: 4 changes · 1 of 2 scenarios pass'),
    ).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Add node' })).not.toBeInTheDocument();
    // Cards carry their change; the new node is drawn although the draft doesn't have it.
    // Its card, and its row in the Issues tab.
    expect(await screen.findAllByText('find_booking')).toHaveLength(2);
    expect(screen.getAllByText('Changed')).toHaveLength(2);
    // React Flow hides a card until it's measured, which jsdom never does for a new one.
    expect(screen.getByText('Added')).toBeInTheDocument();
    // The draft itself is untouched.
    expect(draftNames()).not.toContain('find_booking');
  });

  it('says when no scenario has run since the last change', async () => {
    open({ ...proposed, proposal: { ...proposal, results: {} } });

    expect(
      within(await bar()).getByText(
        'Copilot proposal: 4 changes · no scenarios run since the last change',
      ),
    ).toBeVisible();
  });

  it('lists the changes, and shows a changed field before and after', async () => {
    open(proposed);

    await userEvent.click(await screen.findByRole('tab', { name: '4 changes' }));
    await userEvent.click(screen.getByText('`offer_times`: task messages changed'));

    // On the card's prompt too; in the side panel, it's marked as added.
    const shown = await screen.findAllByText(MOVE_ON_TEXT, { exact: false });
    expect(shown.some((element) => element.tagName === 'INS')).toBe(true);
    expect(screen.getByText('Scenario added: A caller who wants to cancel')).toBeVisible();
  });

  it('opens a score on the proposal in the right column', async () => {
    server.use(...scenariosHandlers({ ran: true }));
    open(proposed);

    await userEvent.click(await screen.findByRole('tab', { name: '4 changes' }));
    await userEvent.click(
      screen.getByRole('button', { name: 'Books a check-up: 3/3, open the run' }),
    );

    expect(await screen.findByRole('heading', { name: 'Books a check-up' })).toBeVisible();
  });

  it("shows the proposal's issues in the Issues tab", async () => {
    open(proposed);

    expect(await screen.findByRole('tab', { name: '1 warning' })).toBeVisible();
    expect(screen.getByText('find_booking calls no tool to find the booking.')).toBeVisible();
  });

  it('accepts: the draft takes the proposal and the review ends', async () => {
    const accepted: ConversationView = { ...proposed, proposal: null };
    server.use(
      http.post(`${api}/agents/scheduler/copilot/accept`, () => {
        server.use(...copilotHandlers(accepted));
        return HttpResponse.json(accepted);
      }),
    );
    open(proposed);

    await userEvent.click(within(await bar()).getByRole('button', { name: 'Accept' }));

    await waitFor(() =>
      expect(screen.queryByRole('region', { name: 'Proposal review' })).not.toBeInTheDocument(),
    );
    expect(draftNames()).toEqual(nodesOf(proposal.graph).map((n) => n.name));
    // The new node keeps the place the review gave it.
    expect(useEditorStore.getState().layout.find_booking).toBeDefined();
    expect(screen.getByRole('button', { name: 'Add node' })).toBeVisible();
    expect(screen.queryByRole('tab', { name: '4 changes' })).not.toBeInTheDocument();
  });

  it('accepts the cards the Copilot moved: the editor keeps their new places', async () => {
    const moved = { x: 640, y: 352 };
    const moving: ConversationView = {
      ...proposed,
      proposal: { ...proposal, layout: { greeting: moved } },
    };
    const accepted: ConversationView = { ...proposed, proposal: null };
    server.use(
      http.post(`${api}/agents/scheduler/copilot/accept`, () => {
        server.use(...copilotHandlers(accepted));
        return HttpResponse.json(accepted);
      }),
    );
    open(moving);

    await userEvent.click(within(await bar()).getByRole('button', { name: 'Accept' }));

    await waitFor(() => expect(useEditorStore.getState().layout.greeting).toEqual(moved));
  });

  it('says why when the backend refuses to accept', async () => {
    server.use(
      http.post(`${api}/agents/scheduler/copilot/accept`, () =>
        HttpResponse.json(
          { detail: 'The draft changed since the proposal was made; discard it and ask again.' },
          { status: 409 },
        ),
      ),
    );
    open(proposed);

    await userEvent.click(within(await bar()).getByRole('button', { name: 'Accept' }));

    expect(
      await screen.findByText(
        'The draft changed since the proposal was made; discard it and ask again.',
      ),
    ).toBeVisible();
    expect(draftNames()).not.toContain('find_booking');
  });

  it('discards: the draft stays as it was and the canvas unlocks', async () => {
    const discarded: ConversationView = { ...proposed, proposal: null };
    server.use(
      http.post(`${api}/agents/scheduler/copilot/discard`, () => {
        server.use(...copilotHandlers(discarded));
        return HttpResponse.json(discarded);
      }),
    );
    open(proposed);

    await userEvent.click(within(await bar()).getByRole('button', { name: 'Discard' }));

    expect(await screen.findByRole('button', { name: 'Add node' })).toBeVisible();
    expect(draftNames()).toEqual(nodesOf(base).map((n) => n.name));
  });

  it('locks the draft while the Copilot works, before any proposal', async () => {
    open({ ...emptyConversation, status: 'running', turns: [question] });

    expect(within(await bar()).getByText(/The Copilot is working/)).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Name' })).toBeDisabled();
  });

  it('loads the proposal again as the Copilot edits it', async () => {
    open({ ...proposed, status: 'running' });

    await waitFor(() => expect(sources).toHaveLength(1));
    const before = loads;
    emit(sources[0], 1, 'edit', { diff: {}, issues: [] });

    await waitFor(() => expect(loads).toBe(before + 1));
  });
});
