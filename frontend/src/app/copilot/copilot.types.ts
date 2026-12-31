import type { ToolStep } from 'client/types.gen';

// One event of a round, as the events route streams it: `id`, `event` (its type) and
// JSON `data`.
export type CopilotEvent =
  | { id: number; type: 'text'; data: { delta: string } }
  | {
      id: number;
      type: 'tool_call';
      data: { call_id: string; tool: string; arguments: Record<string, unknown> };
    }
  | { id: number; type: 'tool_result'; data: { call_id: string; tool: string; result: unknown } }
  | { id: number; type: 'edit'; data: { diff: unknown; issues: unknown[] } }
  | {
      id: number;
      type: 'scenario_progress';
      data: { run_id: string; scenario_id: string; done: number; of: number };
    }
  | { id: number; type: 'proposal_ready'; data: { summary: string; diff: unknown } }
  | { id: number; type: 'round_done'; data: Record<string, never> }
  | { id: number; type: 'error'; data: { message: string } };

export type CopilotEventType = CopilotEvent['type'];

// Every event type, for listening to each by name on the stream.
export const EVENT_TYPES: CopilotEventType[] = [
  'text',
  'tool_call',
  'tool_result',
  'edit',
  'scenario_progress',
  'proposal_ready',
  'round_done',
  'error',
];

// The round going on, built from its events: the stored conversation holds the
// Copilot's turn only once the round ends.
export interface LiveRound {
  // The id of the last event applied, to resume after it.
  lastId: number;
  text: string;
  steps: ChatStep[];
  // Calls done per scenario in the scenario run going on.
  progress: Record<string, ScenarioProgress>;
  ended: boolean;
  error: string | null;
}

export interface ScenarioProgress {
  done: number;
  of: number;
}

// A tool step as the chat shows it: a stored one, or a live one still waiting for its result.
export type ChatStep = Omit<ToolStep, 'result'> & { result?: unknown; pending?: boolean };

// What `run_scenarios` answers with.
export interface RunSummary {
  on: 'proposal' | 'draft';
  run_id: string;
  results: { id: string; name: string; score: string; passed: boolean }[];
}
