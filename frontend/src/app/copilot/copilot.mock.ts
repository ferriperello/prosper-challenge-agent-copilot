import type { ConversationView, ToolStep, Turn } from 'client/types.gen';
import { HttpResponse, http } from 'msw';

const api = 'http://localhost:7860';

export const emptyConversation: ConversationView = {
  id: '2026-12-31T10-00-00-000000',
  agent_id: 'scheduler',
  started_at: '2026-12-31T10:00:00+00:00',
  status: 'idle',
  turns: [],
  proposal: null,
};

export const question: Turn = {
  role: 'user',
  text: "What's wrong with the calls?",
  at: '2026-12-31T10:00:05+00:00',
};

const step = (call_id: string, tool: string, args: ToolStep['arguments'], result: unknown) => ({
  call_id,
  tool,
  arguments: args,
  result,
});

export const answer: Turn = {
  role: 'assistant',
  text: 'Booked calls stop in `offer_times`. **I proposed a fix.**',
  at: '2026-12-31T10:01:40+00:00',
  steps: [
    step('c1', 'call_stats', {}, { calls: 12 }),
    step('c2', 'read_call', { call_id: 'c-07' }, { id: 'c-07', transcript: [] }),
    step(
      'c3',
      'edit_text',
      { node: 'offer_times', old: 'say goodbye', new: 'move on to confirm' },
      { applied: 'edit_text', issues: [] },
    ),
    step(
      'c4',
      'run_scenarios',
      {},
      {
        on: 'proposal',
        run_id: '2026-12-31T10-01-00-000000-cd34',
        results: [
          { id: 'booking', name: 'Books a check-up', score: '3/3', passed: true },
          { id: 'cancel', name: 'A caller who wants to cancel', score: '2/3', passed: false },
        ],
      },
    ),
  ],
};

export const talkedTo: ConversationView = { ...emptyConversation, turns: [question, answer] };

// Handlers over one conversation in memory. Sending a message answers it `running`, with
// your turn added, and it reads so until `setConversation` changes it.
export const copilotHandlers = (conversation: ConversationView = emptyConversation) => {
  let current = conversation;
  return [
    http.get(`${api}/agents/:agentId/copilot`, () => HttpResponse.json(current)),
    http.post<never, { text: string }>(
      `${api}/agents/:agentId/copilot/messages`,
      async ({ request }) => {
        const { text } = await request.json();
        const sent: ConversationView = {
          ...current,
          status: 'running',
          turns: [...current.turns, { role: 'user', text, at: '2026-12-31T10:05:00+00:00' }],
        };
        current = sent;
        return HttpResponse.json(sent, { status: 202 });
      },
    ),
    http.post(`${api}/agents/:agentId/copilot/new`, () => {
      current = { ...emptyConversation, id: '2026-12-31T11-00-00-000000' };
      return HttpResponse.json(current);
    }),
  ];
};

// Changes what the conversation reads as from now on, such as when a round ends.
export const setConversation = (conversation: ConversationView) =>
  http.get(`${api}/agents/:agentId/copilot`, () => HttpResponse.json(conversation));
