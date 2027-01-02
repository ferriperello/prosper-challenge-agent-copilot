import { apiUrl } from 'app/api';
import { type CopilotEvent, EVENT_TYPES, type LiveRound } from './copilot.types';

export const emptyRound = (): LiveRound => ({
  lastId: 0,
  text: '',
  steps: [],
  progress: {},
  ended: false,
  error: null,
});

// The round after one more event. Pure, so the dock keeps the round with `useReducer`.
// An event already applied (a replay after a reconnect) changes nothing.
export function applyEvent(round: LiveRound, event: CopilotEvent): LiveRound {
  if (event.id <= round.lastId) return round;
  const next = { ...round, lastId: event.id };
  switch (event.type) {
    case 'text':
      return { ...next, text: round.text + event.data.delta };
    case 'tool_call':
      return {
        ...next,
        steps: [
          ...round.steps,
          {
            call_id: event.data.call_id,
            tool: event.data.tool,
            arguments: event.data.arguments,
            pending: true,
          },
        ],
        // A new scenario run starts counting from nothing.
        progress: event.data.tool === 'run_scenarios' ? {} : round.progress,
      };
    case 'tool_result':
      return {
        ...next,
        steps: round.steps.map((step) =>
          step.call_id === event.data.call_id
            ? { ...step, result: event.data.result, pending: false }
            : step,
        ),
      };
    case 'scenario_progress': {
      const { scenario_id, done, of } = event.data;
      return { ...next, progress: { ...round.progress, [scenario_id]: { done, of } } };
    }
    case 'round_done':
      return { ...next, ended: true };
    case 'error':
      return { ...next, ended: true, error: event.data.message };
    // `edit` and `proposal_ready` are for the proposal's review; the chat shows the
    // steps and the reply they come with.
    default:
      return next;
  }
}

const isEnding = (type: string) => type === 'round_done' || type === 'error';

interface FollowHandlers {
  onEvent: (event: CopilotEvent) => void;
  // The stream dropped before the round ended, such as when the backend restarted.
  onLost: () => void;
}

// Follows the agent's current round: its events after `after`, then new ones, until it ends.
// A browser's `EventSource` reconnects on its own whenever a stream closes, and the
// backend closes it when the round ends; so it's closed here on the last event, and on
// a drop, which the dock handles by loading the conversation again.
// Returns a function that stops following.
export function followRound(agentId: string, after: number, handlers: FollowHandlers) {
  const url = new URL(`${apiUrl}/agents/${encodeURIComponent(agentId)}/copilot/events`);
  if (after > 0) url.searchParams.set('after', String(after));
  const source = new EventSource(url);

  for (const type of EVENT_TYPES) {
    source.addEventListener(type, (message) => {
      // The stream's own "error" event and a dropped connection share the name `error`;
      // only the stream's carries data.
      if (!(message instanceof MessageEvent) || typeof message.data !== 'string') {
        if (type !== 'error') return;
        source.close();
        handlers.onLost();
        return;
      }
      let data: unknown;
      try {
        data = JSON.parse(message.data);
      } catch {
        // An event we can't read ends this stream like a drop; the dock then loads again.
        source.close();
        handlers.onLost();
        return;
      }
      const event = { id: Number(message.lastEventId), type, data } as CopilotEvent;
      if (isEnding(type)) source.close();
      handlers.onEvent(event);
    });
  }
  return () => source.close();
}
