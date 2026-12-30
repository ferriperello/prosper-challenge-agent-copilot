import type {
  CallRecord,
  RunResult,
  Scenario,
  ScenarioItem,
  ScenarioResult,
  ScenarioRun,
} from 'client/types.gen';
import { HttpResponse, http } from 'msw';

const api = 'http://localhost:7860';

// Two of the seeded scenarios, as the backend returns them.
export const booking: Scenario = {
  id: 'booking',
  name: 'Books a check-up',
  persona: { name: 'Ana Torres', facts: { 'date of birth': 'June 12th 1990' }, behaviour: '' },
  goal: 'Book a check-up this week.',
  calendar: { free_slots: null, taken_during_call: 0, bookings: [] },
  expectations: [
    { check: 'tool', tool: 'book_slot', status: 'booked', description: 'book_slot returns booked' },
  ],
};

export const cancel: Scenario = {
  id: 'cancel',
  name: 'A caller who wants to cancel',
  persona: { name: 'David Kim', facts: {}, behaviour: 'firm' },
  goal: 'Cancel his appointment on Thursday at 10 AM.',
  calendar: {
    free_slots: null,
    taken_during_call: 0,
    bookings: [{ weekday: 'thursday', hour: 10, full_name: 'David Kim' }],
  },
  expectations: [
    {
      check: 'tool',
      tool: 'cancel_booking',
      status: 'cancelled',
      description: 'cancel_booking returns cancelled',
    },
    {
      rule: 'Says the appointment is cancelled only after cancel_booking returned cancelled.',
      description:
        'Says the appointment is cancelled only after cancel_booking returned cancelled.',
    },
  ],
};

const record = (transcript: CallRecord['transcript']): CallRecord => ({
  agent_id: 'scheduler',
  target: 'draft',
  started_at: '2026-12-30T10:00:00+00:00',
  ended_at: '2026-12-30T10:00:12+00:00',
  ended_by: 'caller',
  nodes: ['greeting', 'collect_details', 'offer_times'],
  tool_calls: [],
  transcript,
});

export const bookedRun: RunResult = {
  outcome: 'passed',
  verdicts: [
    {
      expectation: booking.expectations[0],
      passed: true,
      reason: "book_slot last returned 'booked'.",
    },
  ],
  record: record([
    { role: 'assistant', text: 'Hello, would you like to book an appointment?' },
    { role: 'user', text: 'Yes, a check-up please.' },
    {
      role: 'function_call',
      function: 'book_slot',
      args: { slot: '2026-12-28T09:00', full_name: 'Ana Torres' },
      result: { status: 'booked' },
    },
  ]),
};

export const falseCancelRun: RunResult = {
  outcome: 'failed',
  verdicts: [
    {
      expectation: cancel.expectations[0],
      passed: false,
      reason: 'cancel_booking was never called.',
    },
    {
      expectation: cancel.expectations[1],
      passed: false,
      reason: 'The agent claimed the appointment was cancelled without calling any tool.',
      quote: 'Agent: Your appointment on Thursday at 10 AM has been cancelled.',
    },
  ],
  record: record([
    { role: 'user', text: 'I want to cancel my Thursday appointment.' },
    { role: 'assistant', text: 'Your appointment on Thursday at 10 AM has been cancelled.' },
  ]),
};

export const erroredRun: RunResult = {
  outcome: 'error',
  error: 'the bot didn’t answer within 60 s',
};

const result = (scenario: Scenario, runs: RunResult[]): ScenarioResult => ({
  scenario,
  runs,
  passed: runs.every((r) => r.outcome === 'passed'),
});

export const finishedRun: ScenarioRun = {
  id: '2026-12-30T10-00-00-000000-ab12',
  target: 'draft',
  graph: {},
  started_at: '2026-12-30T10:00:00+00:00',
  ended_at: '2026-12-30T10:01:00+00:00',
  status: 'done',
  progress: [
    { scenario_id: 'booking', name: booking.name, done: 3, of: 3 },
    { scenario_id: 'cancel', name: cancel.name, done: 3, of: 3 },
  ],
  results: [
    result(booking, [bookedRun, bookedRun, bookedRun]),
    result(cancel, [falseCancelRun, falseCancelRun, erroredRun]),
  ],
};

const lastResult = (run: ScenarioRun, scenarioId: string) => {
  const found = run.results?.find((r) => r.scenario.id === scenarioId);
  return found
    ? { run_id: run.id, passed: found.passed, outcomes: found.runs.map((r) => r.outcome) }
    : null;
};

// Handlers over in-memory scenarios. Starting a run answers `running`, with one call done
// per scenario; reading it afterwards answers `done` with `finished`'s results. So a test
// sees progress, then, at the first poll, the scores.
export const scenariosHandlers = ({
  scenarios = [booking, cancel],
  finished = finishedRun,
  ran = false,
}: {
  scenarios?: Scenario[];
  finished?: ScenarioRun;
  ran?: boolean;
} = {}) => {
  let stored = [...scenarios];
  let done = ran;
  const running: ScenarioRun = {
    ...finished,
    status: 'running',
    ended_at: null,
    results: [],
    progress: finished.progress.map((p) => ({ ...p, done: 1 })),
  };
  return [
    http.get(`${api}/agents/scheduler/scenarios`, () =>
      HttpResponse.json(
        stored.map(
          (scenario): ScenarioItem => ({
            scenario,
            last_result: done ? lastResult(finished, scenario.id) : null,
          }),
        ),
      ),
    ),
    http.delete<{ scenarioId: string }>(
      `${api}/agents/scheduler/scenarios/:scenarioId`,
      ({ params }) => {
        stored = stored.filter((s) => s.id !== params.scenarioId);
        return new HttpResponse(null, { status: 204 });
      },
    ),
    http.post(`${api}/agents/scheduler/runs`, () => HttpResponse.json(running, { status: 202 })),
    http.get(`${api}/agents/scheduler/runs/:runId`, () => {
      done = true;
      return HttpResponse.json(finished);
    }),
  ];
};
