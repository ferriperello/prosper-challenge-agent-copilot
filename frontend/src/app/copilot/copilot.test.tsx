import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEditorStore } from 'app/editor';
import type { AgentDetail, AgentGraph, ConversationView } from 'client/types.gen';
import { HttpResponse, http } from 'msw';
import { renderApp } from 'tests/render-app';
import { server } from 'tests/setup';
import scheduler from '../../../../backend/example_flow.json';
import { finishedRun, scenariosHandlers } from '../scenarios/scenarios.mock';
import {
  copilotHandlers,
  emptyConversation,
  question,
  setConversation,
  talkedTo,
} from './copilot.mock';
import type { CopilotEvent } from './copilot.types';
import { applyEvent, emptyRound } from './copilot-feed';
import { drop, emit, type Source, stubEventSource } from './event-source.mock';
import { retryDelay } from './live-round';
import { describeStep } from './step-label';

const api = 'http://localhost:7860';
const detail: AgentDetail = {
  id: 'scheduler',
  graph: structuredClone(scheduler) as AgentGraph,
  layout: {},
  versions: [1],
  issues: [],
};

// The order the backend got the draft and the message in.
let received: string[];
let sources: Source[];

beforeEach(() => {
  sources = stubEventSource();
  received = [];
  server.use(
    http.get(`${api}/agents/scheduler`, () => HttpResponse.json(detail)),
    http.get(`${api}/tools`, () => HttpResponse.json([])),
    http.put(`${api}/agents/scheduler/draft`, () => {
      received.push('draft');
      return HttpResponse.json({ issues: [] });
    }),
    http.post(`${api}/agents/validate`, () => HttpResponse.json({ issues: [] })),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  server.events.removeAllListeners();
});

const running = (conversation: ConversationView): ConversationView => ({
  ...conversation,
  status: 'running',
});

describe('the live round', () => {
  const call = (id: number, callId: string, tool: string): CopilotEvent => ({
    id,
    type: 'tool_call',
    data: { call_id: callId, tool, arguments: {} },
  });

  it('builds steps and text from events', () => {
    let round = emptyRound();
    round = applyEvent(round, call(1, 'c1', 'call_stats'));
    round = applyEvent(round, {
      id: 2,
      type: 'tool_result',
      data: { call_id: 'c1', tool: 'call_stats', result: { calls: 12 } },
    });
    round = applyEvent(round, { id: 3, type: 'text', data: { delta: 'Calls stop ' } });
    round = applyEvent(round, { id: 4, type: 'text', data: { delta: 'in offer_times.' } });

    expect(round.steps).toEqual([
      { call_id: 'c1', tool: 'call_stats', arguments: {}, result: { calls: 12 }, pending: false },
    ]);
    expect(round.text).toBe('Calls stop in offer_times.');
    expect(round.lastId).toBe(4);
  });

  it('ignores an event it already has, as after a reconnect', () => {
    const round = applyEvent(emptyRound(), { id: 1, type: 'text', data: { delta: 'Hi' } });
    expect(applyEvent(round, { id: 1, type: 'text', data: { delta: 'Hi' } }).text).toBe('Hi');
  });

  it('counts calls per scenario, from nothing at each new run', () => {
    let round = applyEvent(emptyRound(), call(1, 'c1', 'run_scenarios'));
    const progress = (id: number, done: number): CopilotEvent => ({
      id,
      type: 'scenario_progress',
      data: { run_id: 'r1', scenario_id: 'booking', done, of: 3 },
    });
    round = applyEvent(round, progress(2, 1));
    round = applyEvent(round, progress(3, 2));
    expect(round.progress).toEqual({ booking: { done: 2, of: 3 } });

    round = applyEvent(round, call(4, 'c2', 'run_scenarios'));
    expect(round.progress).toEqual({});
  });

  it('ends on an error, keeping its message', () => {
    const round = applyEvent(emptyRound(), {
      id: 1,
      type: 'error',
      data: { message: 'rate limited' },
    });
    expect(round).toMatchObject({ ended: true, error: 'rate limited' });
  });
});

describe('following again after a drop', () => {
  it('goes at once after one drop, then waits longer each time, up to 30 s', () => {
    expect([1, 2, 3, 4, 7, 20].map(retryDelay)).toEqual([0, 1000, 2000, 4000, 30_000, 30_000]);
  });
});

describe('step lines', () => {
  const line = (tool: string, args: Record<string, unknown> = {}) =>
    describeStep({ call_id: 'c', tool, arguments: args });

  it('say what the Copilot read or changed', () => {
    expect(line('read_call', { call_id: 'c-07' })).toBe('Read call c-07');
    expect(line('edit_text', { node: 'offer_times', old: 'a', new: 'b' })).toBe(
      'Edited text in `offer_times`',
    );
    expect(line('update_node', { node: 'confirm', task_messages: [], tools: [] })).toBe(
      'Edited `confirm`: task message, tools',
    );
    expect(line('add_edge', { node: 'greeting', edge: { function: 'go_to_cancel' } })).toBe(
      'Added edge `go_to_cancel` to `greeting`',
    );
    expect(line('run_scenarios', { on: 'draft' })).toBe('Ran scenarios on the draft');
  });
});

describe('copilot dock', () => {
  it('opens with the conversation when the agent has one', async () => {
    server.use(...copilotHandlers(talkedTo));
    renderApp('/agents/scheduler');

    const dock = await screen.findByRole('complementary', { name: 'Copilot' });
    expect(within(dock).getByText(question.text)).toBeVisible();
    // Steps as lines in words, and the reply as markdown.
    expect(within(dock).getByText('Read call c-07')).toBeVisible();
    expect(within(dock).getByText('Edited text in `offer_times`')).toBeVisible();
    expect(within(dock).getByText('I proposed a fix.').tagName).toBe('STRONG');
  });

  it('shows a step’s raw call when you click it', async () => {
    server.use(...copilotHandlers(talkedTo));
    renderApp('/agents/scheduler');

    await userEvent.click(await screen.findByText('Read call c-07'));

    expect(await screen.findByText('{"call_id":"c-07"}')).toBeVisible();
  });

  it('starts collapsed for a fresh agent, and opens from the button', async () => {
    server.use(...copilotHandlers(emptyConversation));
    renderApp('/agents/scheduler');

    await userEvent.click(await screen.findByRole('button', { name: 'Open the Copilot' }));

    expect(screen.getByRole('complementary', { name: 'Copilot' })).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Collapse the Copilot' }));
    expect(screen.queryByRole('complementary', { name: 'Copilot' })).not.toBeInTheDocument();
  });

  it('opens a scenario score’s run in the right column', async () => {
    server.use(
      ...copilotHandlers(talkedTo),
      ...scenariosHandlers({ finished: { ...finishedRun, target: 'proposal' }, ran: true }),
    );
    renderApp('/agents/scheduler');

    await userEvent.click(
      await screen.findByRole('button', { name: 'Books a check-up: 3/3, open the run' }),
    );

    expect(await screen.findByText("On the Copilot's proposal")).toBeVisible();
    expect(screen.getByRole('heading', { name: 'Books a check-up' })).toBeVisible();
  });

  it('sends a message after saving the draft, then follows the round live', async () => {
    server.use(...copilotHandlers(talkedTo));
    server.events.on('request:start', ({ request }) => {
      if (request.url.endsWith('/copilot/messages')) received.push('message');
    });
    renderApp('/agents/scheduler');

    const box = await screen.findByRole('textbox', { name: 'Message' });
    // An edit not yet autosaved: the Copilot must read it.
    act(() => useEditorStore.getState().updateAgent({ persona: 'Warm and brief.' }));
    await userEvent.type(box, 'Add a date of birth question{Enter}');

    expect(await screen.findByText('Add a date of birth question')).toBeVisible();
    expect(received).toEqual(['draft', 'message']);
    await waitFor(() => expect(sources).toHaveLength(1));
    const [source] = sources;
    expect(source.url).toBe(`${api}/agents/scheduler/copilot/events`);
    expect(screen.getByRole('textbox', { name: 'Message' })).toBeDisabled();

    emit(source, 1, 'tool_call', { call_id: 'c9', tool: 'get_graph', arguments: {} });
    expect(await screen.findByText('Read the graph …')).toBeVisible();
    emit(source, 2, 'tool_result', { call_id: 'c9', tool: 'get_graph', result: {} });
    emit(source, 3, 'text', { delta: 'Done: it now asks for the ' });
    emit(source, 4, 'text', { delta: 'date of birth.' });
    expect(await screen.findByText('Done: it now asks for the date of birth.')).toBeVisible();

    // The round ends: the stream is closed, and the stored conversation takes over.
    server.use(
      setConversation({
        ...talkedTo,
        turns: [
          ...talkedTo.turns,
          { role: 'user', text: 'Add a date of birth question', at: '2026-12-31T10:05:00+00:00' },
          { role: 'assistant', text: 'Stored reply.', at: '2026-12-31T10:06:00+00:00', steps: [] },
        ],
      }),
    );
    emit(source, 5, 'round_done', {});
    expect(source.close).toHaveBeenCalled();
    expect(await screen.findByText('Stored reply.')).toBeVisible();
    expect(screen.queryByText('Done: it now asks for the date of birth.')).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Message' })).toBeEnabled();
  });

  it('locks the agent’s fields while the message is on its way', async () => {
    let answer: () => void = () => {};
    const answered = new Promise<void>((resolve) => {
      answer = resolve;
    });
    // The first handler that matches answers, so this one goes before the mock's.
    server.use(
      http.post(`${api}/agents/scheduler/copilot/messages`, async () => {
        await answered;
        return HttpResponse.json(running(talkedTo));
      }),
      ...copilotHandlers(talkedTo),
    );
    renderApp('/agents/scheduler');

    const persona = await screen.findByLabelText('Persona');
    expect(persona).toBeEnabled();
    await userEvent.type(await screen.findByRole('textbox', { name: 'Message' }), 'Hi{Enter}');

    await waitFor(() => expect(persona).toBeDisabled());
    answer();
  });

  it('catches up on a round already running when it opens', async () => {
    server.use(...copilotHandlers(running({ ...emptyConversation, turns: [question] })));
    renderApp('/agents/scheduler');

    // The dock opens on its own, and the round is replayed from its first event.
    await screen.findByRole('complementary', { name: 'Copilot' });
    await waitFor(() => expect(sources).toHaveLength(1));
    emit(sources[0], 1, 'tool_call', { call_id: 'c1', tool: 'call_stats', arguments: {} });
    expect(await screen.findByText('Read the call funnel …')).toBeVisible();
  });

  it('keeps your place in the chat when you scrolled up to read', async () => {
    // jsdom lays nothing out, so the chat's sizes are set by hand.
    const height = vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(900);
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(300);
    server.use(...copilotHandlers(running({ ...emptyConversation, turns: [question] })));
    renderApp('/agents/scheduler');

    await waitFor(() => expect(sources).toHaveLength(1));
    emit(sources[0], 1, 'text', { delta: 'Looking at the calls.' });
    // The chat's scrolling box is the line's nearest ancestor scrolled to the bottom.
    let chat: HTMLElement | null = await screen.findByText(/Looking at the calls/);
    while (chat && chat.scrollTop !== 900) chat = chat.parentElement;
    if (!chat) throw new Error('the chat never scrolled to the newest line');

    chat.scrollTop = 100;
    fireEvent.scroll(chat);
    emit(sources[0], 2, 'text', { delta: ' Most stop at offer_times.' });

    expect(await screen.findByText(/Most stop at offer_times/)).toBeVisible();
    expect(chat.scrollTop).toBe(100);
    height.mockRestore();
    vi.restoreAllMocks();
  });

  it('follows again from the last event after the stream drops', async () => {
    server.use(...copilotHandlers(running({ ...emptyConversation, turns: [question] })));
    renderApp('/agents/scheduler');

    await waitFor(() => expect(sources).toHaveLength(1));
    emit(sources[0], 7, 'tool_call', { call_id: 'c1', tool: 'call_stats', arguments: {} });
    drop(sources[0]);

    await waitFor(() => expect(sources).toHaveLength(2));
    expect(sources[0].close).toHaveBeenCalled();
    expect(sources[1].url).toBe(`${api}/agents/scheduler/copilot/events?after=7`);
  });

  it('follows again when an event can’t be read', async () => {
    server.use(...copilotHandlers(running({ ...emptyConversation, turns: [question] })));
    renderApp('/agents/scheduler');

    await waitFor(() => expect(sources).toHaveLength(1));
    act(() =>
      sources[0].listeners.text(new MessageEvent('text', { data: '{not json', lastEventId: '3' })),
    );

    await waitFor(() => expect(sources).toHaveLength(2));
    expect(sources[0].close).toHaveBeenCalled();
  });

  it('starts a new conversation', async () => {
    server.use(...copilotHandlers(talkedTo));
    renderApp('/agents/scheduler');

    await screen.findByText(question.text);
    await userEvent.click(screen.getByRole('button', { name: 'New conversation' }));

    await waitFor(() => expect(screen.queryByText(question.text)).not.toBeInTheDocument());
    expect(screen.getByText(/Ask what's wrong with the calls/)).toBeVisible();
  });
});
