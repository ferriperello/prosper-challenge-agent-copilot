import type { AgentGraph, ConversationView, NodeModel, ProposalView } from 'client/types.gen';
import scheduler from '../../../../backend/example_flow.json';
import { emptyConversation, question } from '../copilot/copilot.mock';
import { finishedRun } from '../scenarios/scenarios.mock';

export const base = structuredClone(scheduler) as AgentGraph;

const MOVE_ON = ' Once the slot is booked, move on to confirm.';
const node = (graph: AgentGraph, name: string) =>
  (graph.nodes ?? []).find((n) => n.name === name) as NodeModel;

// The seeded scheduler as the Copilot might change it: `offer_times` moves on to confirm,
// `collect_details` is renamed, and a new `find_booking` node hangs off `greeting`.
const edited = (): AgentGraph => {
  const graph = structuredClone(base);
  const offer = node(graph, 'offer_times');
  offer.task_messages = [
    { role: 'developer', content: `${offer.task_messages?.[0]?.content}${MOVE_ON}` },
  ];
  node(graph, 'collect_details').name = 'collect_patient';
  const greeting = node(graph, 'greeting');
  greeting.edges = [
    ...(greeting.edges ?? []).map((e) => ({ ...e, target: 'collect_patient' })),
    {
      function: 'go_to_find_booking',
      description: 'The caller wants to cancel or move an appointment.',
      target: 'find_booking',
    },
  ];
  graph.nodes = [
    ...(graph.nodes ?? []),
    {
      name: 'find_booking',
      task_messages: [{ role: 'developer', content: "Find the caller's appointment by name." }],
      end: true,
    },
  ];
  return graph;
};

export const proposal: ProposalView = {
  base,
  graph: edited(),
  diff: {
    agent: [],
    nodes: [
      { node: 'collect_patient', change: 'changed', renamed_from: 'collect_details', fields: [] },
      {
        node: 'offer_times',
        change: 'changed',
        fields: [
          {
            field: 'task_messages',
            before: node(base, 'offer_times').task_messages,
            after: node(edited(), 'offer_times').task_messages,
          },
        ],
      },
      { node: 'find_booking', change: 'added', fields: [] },
    ],
    edges: [{ node: 'greeting', function: 'go_to_find_booking', change: 'added', fields: [] }],
  },
  issues: [
    {
      severity: 'warning',
      node: 'find_booking',
      message: 'find_booking calls no tool to find the booking.',
    },
  ],
  scenarios: [{ id: 'cancel', name: 'A caller who wants to cancel' }],
  results: {
    booking: {
      id: 'booking',
      name: 'Books a check-up',
      score: '3/3',
      passed: true,
      run_id: finishedRun.id,
    },
    cancel: {
      id: 'cancel',
      name: 'A caller who wants to cancel',
      score: '2/3',
      passed: false,
      run_id: finishedRun.id,
    },
  },
  summary: 'Calls now **move on to confirm** after booking.',
  addresses: [],
  layout: {},
};

export const MOVE_ON_TEXT = MOVE_ON.trim();

// A conversation whose round ended with the proposal waiting for review.
export const proposed: ConversationView = {
  ...emptyConversation,
  turns: [
    question,
    { role: 'assistant', text: 'I proposed a fix.', at: '2026-12-31T10:02:00+00:00' },
  ],
  proposal,
};
