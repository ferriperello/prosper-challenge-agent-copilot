import type { AgentDetail, AgentSummary } from 'client/types.gen';
import { HttpResponse, http } from 'msw';

const api = 'http://localhost:7860';

// The seeded agent, as the backend lists it.
export const scheduler: AgentSummary = { id: 'scheduler', name: 'Prosper Scheduler' };

const detail = (agent: AgentSummary): AgentDetail => ({
  id: agent.id,
  graph: { name: agent.name, initial_node: 'greeting', nodes: [] },
  layout: {},
  versions: [],
  issues: [],
});

// Handlers that keep the agents in memory, so a created agent can be fetched afterwards.
export const agentsHandlers = (agents: AgentSummary[] = [scheduler]) => [
  http.get(`${api}/agents`, () => HttpResponse.json(agents)),
  http.post<never, { name: string }>(`${api}/agents`, async ({ request }) => {
    const { name } = await request.json();
    const agent = { id: name.toLowerCase().replace(/\W+/g, '-'), name };
    agents.push(agent);
    return HttpResponse.json(agent, { status: 201 });
  }),
  http.get<{ agentId: string }>(`${api}/agents/:agentId`, ({ params }) => {
    const agent = agents.find((a) => a.id === params.agentId);
    return agent ? HttpResponse.json(detail(agent)) : new HttpResponse(null, { status: 404 });
  }),
];
