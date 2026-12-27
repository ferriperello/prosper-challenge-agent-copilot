import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEditorStore } from 'app/editor';
import type { AgentDetail, AgentGraph, IssueModel } from 'client/types.gen';
import { HttpResponse, http } from 'msw';
import type { ReactNode } from 'react';
import { renderApp } from 'tests/render-app';
import { server } from 'tests/setup';
import scheduler from '../../../../backend/example_flow.json';

// The Pipecat client needs WebRTC, which jsdom doesn't have. The packages are mocked at
// their boundary: the client's calls are recorded, and the tests play the bot's side by
// calling the event handlers the panel subscribed.
const pipecat = vi.hoisted(() => ({
  client: { startBotAndConnect: vi.fn(), disconnect: vi.fn() },
  transportState: 'disconnected',
  handlers: {} as Record<string, (data?: unknown) => void>,
  messages: [] as unknown[],
  sendText: vi.fn(),
}));

vi.mock('@pipecat-ai/client-js', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@pipecat-ai/client-js')>()),
  PipecatClient: vi.fn(function PipecatClient() {}),
}));
vi.mock('@pipecat-ai/small-webrtc-transport', () => ({
  SmallWebRTCTransport: vi.fn(function SmallWebRTCTransport() {}),
}));
vi.mock('@pipecat-ai/client-react', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@pipecat-ai/client-react')>()),
  PipecatClientProvider: ({ children }: { children: ReactNode }) => children,
  PipecatClientAudio: () => null,
  usePipecatClient: () => pipecat.client,
  usePipecatClientTransportState: () => pipecat.transportState,
  usePipecatClientMicControl: () => ({ enableMic: vi.fn(), isMicEnabled: true }),
  usePipecatConversation: () => ({ messages: pipecat.messages, sendText: pipecat.sendText }),
  useRTVIClientEvent: (event: string, handler: (data?: unknown) => void) => {
    pipecat.handlers[event] = handler;
  },
}));

const api = 'http://localhost:7860';
const agent = (versions: number[]): AgentDetail => ({
  id: 'scheduler',
  graph: structuredClone(scheduler) as AgentGraph,
  layout: {},
  versions,
  issues: [],
});
const noPrompt: IssueModel = {
  severity: 'error',
  message: "'confirm' has no way out and does not end the call.",
  node: 'confirm',
  function: null,
};

const openCallPanel = async ({ versions = [1], issues = [] as IssueModel[] } = {}) => {
  server.use(
    http.get(`${api}/agents/scheduler`, () => HttpResponse.json(agent(versions))),
    http.get(`${api}/tools`, () => HttpResponse.json([])),
    http.put(`${api}/agents/scheduler/draft`, () => HttpResponse.json({ issues: [] })),
    http.post(`${api}/agents/validate`, () => HttpResponse.json({ issues })),
  );
  renderApp('/agents/scheduler');
  await userEvent.click(await screen.findByRole('button', { name: 'Test call' }));
};

beforeEach(() => {
  pipecat.client.startBotAndConnect.mockReset().mockResolvedValue({});
  pipecat.client.disconnect.mockReset().mockResolvedValue(undefined);
  pipecat.transportState = 'disconnected';
  pipecat.handlers = {};
  pipecat.messages = [];
  pipecat.sendText.mockReset().mockResolvedValue('msg-1');
});

describe('test call', () => {
  it('starts a call on the draft, naming the agent and the target', async () => {
    await openCallPanel();
    await userEvent.click(screen.getByRole('button', { name: 'Start call' }));

    expect(pipecat.client.startBotAndConnect).toHaveBeenCalledWith({
      endpoint: `${api}/start`,
      requestData: { transport: 'webrtc', body: { agent_id: 'scheduler', target: 'draft' } },
    });
  });

  it('refuses a draft with errors, marks them, and starts no call', async () => {
    await openCallPanel({ issues: [noPrompt] });
    await userEvent.click(screen.getByRole('button', { name: 'Start call' }));

    expect(await screen.findByText('Fix the marked errors to call.')).toBeInTheDocument();
    expect(useEditorStore.getState().marks).toEqual([noPrompt]);
    expect(pipecat.client.startBotAndConnect).not.toHaveBeenCalled();
  });

  it('offers the latest version only once one is saved', async () => {
    await openCallPanel({ versions: [] });
    expect(screen.getByRole('button', { name: 'Latest version' })).toBeDisabled();
  });

  it('shows which target is chosen', async () => {
    await openCallPanel();
    const draft = screen.getByRole('button', { name: 'Draft' });
    const latest = screen.getByRole('button', { name: 'Latest version' });
    expect(draft).toHaveAttribute('aria-pressed', 'true');
    expect(latest).toHaveAttribute('aria-pressed', 'false');

    await userEvent.click(latest);
    expect(latest).toHaveAttribute('aria-pressed', 'true');
    expect(draft).toHaveAttribute('aria-pressed', 'false');
  });

  it('starts a call on the latest version without checking the draft', async () => {
    await openCallPanel({ issues: [noPrompt] });
    await userEvent.click(screen.getByRole('button', { name: 'Latest version' }));
    await userEvent.click(screen.getByRole('button', { name: 'Start call' }));

    expect(pipecat.client.startBotAndConnect).toHaveBeenCalledWith(
      expect.objectContaining({
        requestData: { transport: 'webrtc', body: { agent_id: 'scheduler', target: 'latest' } },
      }),
    );
  });

  it('labels the card the call is in, and clears it when the call ends', async () => {
    await openCallPanel();
    act(() => pipecat.handlers.serverMessage({ type: 'node_changed', node: 'offer_times' }));
    expect(useEditorStore.getState().activeNode).toBe('offer_times');
    expect(await screen.findByText('Live')).toBeInTheDocument();

    act(() => pipecat.handlers.disconnected());
    expect(useEditorStore.getState().activeNode).toBeNull();
    expect(screen.queryByText('Live')).not.toBeInTheDocument();
  });

  it('locks the canvas while the call is live', async () => {
    pipecat.transportState = 'ready';
    await openCallPanel();

    expect(screen.getByRole('status')).toHaveTextContent('Live');
    expect(screen.queryByRole('button', { name: 'Add node' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hang up' })).toBeInTheDocument();
  });

  it('shows tool calls in the transcript with their arguments and result', async () => {
    pipecat.messages = [
      {
        role: 'function_call',
        createdAt: '2026-12-28T10:00:02Z',
        parts: [],
        functionCall: {
          function_name: 'book_slot',
          args: { slot: 'mon-09:00', name: 'Sam Rivera' },
          result: { booked: true },
          status: 'completed',
        },
      },
    ];
    await openCallPanel();

    expect(screen.getByText('book_slot')).toBeInTheDocument();
    expect(screen.getByText('{"slot":"mon-09:00","name":"Sam Rivera"}')).toBeInTheDocument();
    expect(screen.getByText('→ {"booked":true}')).toBeInTheDocument();
  });

  it('sends a typed turn while the call is live', async () => {
    pipecat.transportState = 'ready';
    await openCallPanel();
    const input = screen.getByRole('textbox', { name: 'Message to the agent' });

    await userEvent.type(input, 'I need to see a doctor on Monday{Enter}');
    expect(pipecat.sendText).toHaveBeenCalledWith('I need to see a doctor on Monday');
    expect(input).toHaveValue('');
  });

  it('lets you type only once the call is live', async () => {
    await openCallPanel();
    expect(screen.getByRole('textbox', { name: 'Message to the agent' })).toBeDisabled();
  });

  it('keeps the newest line of the transcript in view', async () => {
    // jsdom lays nothing out, so the transcript's height is set by hand.
    const height = vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(900);
    pipecat.messages = [
      {
        role: 'user',
        createdAt: '2026-12-28T10:00:00Z',
        parts: [
          { text: 'Hi, I want to book a visit.', final: true, createdAt: '2026-12-28T10:00:00Z' },
        ],
      },
    ];
    await openCallPanel();

    // The transcript's scrolling box is the line's nearest ancestor scrolled to the bottom.
    let scrolled: HTMLElement | null = screen.getByText('Hi, I want to book a visit.');
    while (scrolled && scrolled.scrollTop !== 900) scrolled = scrolled.parentElement;
    expect(scrolled).not.toBeNull();
    height.mockRestore();
  });
});
