import type { Funnel } from 'client/types.gen';
import { HttpResponse, http } from 'msw';

const api = 'http://localhost:7860';

// The seeded scheduler's funnel: 12 calls on version 1, most stopping at offer_times.
export const seededFunnel: Funnel = {
  calls: 12,
  nodes: { greeting: 12, collect_details: 11, offer_times: 11, confirm: 5 },
  steps: {
    'greeting → collect_details': 11,
    'collect_details → offer_times': 11,
    'offer_times → confirm': 5,
  },
  last_nodes: { offer_times: 6, confirm: 5, greeting: 1 },
  ended_by: { caller: 7, agent: 5 },
  tools: { check_availability: { returned: 12 }, book_slot: { booked: 9 } },
};

const empty: Funnel = {
  calls: 0,
  nodes: {},
  steps: {},
  last_nodes: {},
  ended_by: {},
  tools: {},
};

// The funnel per version: the seeded one on version 1, none on later versions.
export const callsHandlers = () => [
  http.get(`${api}/agents/:agentId/funnel`, ({ request }) =>
    HttpResponse.json(
      new URL(request.url).searchParams.get('version') === '1' ? seededFunnel : empty,
    ),
  ),
];
