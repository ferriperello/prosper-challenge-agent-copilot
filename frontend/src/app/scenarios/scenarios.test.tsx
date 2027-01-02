import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { AgentDetail, AgentGraph, IssueModel } from 'client/types.gen';
import { HttpResponse, http } from 'msw';
import { renderApp } from 'tests/render-app';
import { server } from 'tests/setup';
import scheduler from '../../../../backend/example_flow.json';
import { RUN_POLL_MS } from './scenarios.client';
import { scenariosHandlers } from './scenarios.mock';

const api = 'http://localhost:7860';
const detail: AgentDetail = {
  id: 'scheduler',
  graph: structuredClone(scheduler) as AgentGraph,
  layout: {},
  versions: [1],
  issues: [],
};

beforeEach(() => {
  server.use(
    http.get(`${api}/agents/scheduler`, () => HttpResponse.json(detail)),
    http.get(`${api}/tools`, () => HttpResponse.json([])),
    http.put(`${api}/agents/scheduler/draft`, () => HttpResponse.json({ issues: [] })),
    http.post(`${api}/agents/validate`, () => HttpResponse.json({ issues: [] })),
  );
});

const openScenariosTab = async () => {
  renderApp('/agents/scheduler');
  await userEvent.click(await screen.findByRole('tab', { name: 'Scenarios' }));
};

// The first poll comes RUN_POLL_MS after the run starts.
const afterThePoll = { timeout: RUN_POLL_MS + 2000 };

describe('scenarios tab', () => {
  it('lists the scenarios, not run yet', async () => {
    server.use(...scenariosHandlers());
    await openScenariosTab();

    expect(await screen.findByText('Books a check-up')).toBeVisible();
    expect(screen.getByText('A caller who wants to cancel')).toBeVisible();
    expect(screen.getAllByText('Not run')).toHaveLength(2);
  });

  it('runs all, showing progress, then the scores', async () => {
    server.use(...scenariosHandlers());
    await openScenariosTab();

    await userEvent.click(await screen.findByRole('button', { name: 'Run all' }));

    expect(await screen.findByText('Running… 2 of 6 calls done')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Run all' })).toBeDisabled();
    expect(
      await screen.findByRole(
        'button',
        { name: 'Books a check-up: 3/3 passed, open the result' },
        afterThePoll,
      ),
    ).toBeVisible();
    expect(
      await screen.findByRole('button', {
        name: 'A caller who wants to cancel: 0/3 passed, open the result',
      }),
    ).toBeVisible();
    expect(screen.getByRole('button', { name: 'Run all' })).toBeEnabled();
  }, 10_000);

  it('runs one scenario by its id', async () => {
    let body: unknown;
    // The first handler that matches answers, so this one goes before the defaults.
    server.use(
      http.post(`${api}/agents/scheduler/runs`, async ({ request }) => {
        body = await request.json();
        return new HttpResponse(null, { status: 500 });
      }),
      ...scenariosHandlers(),
    );
    await openScenariosTab();

    await userEvent.click(await screen.findByRole('button', { name: 'Run Books a check-up' }));

    expect(await screen.findByText("The run couldn't start.")).toBeVisible();
    expect(body).toEqual({ scenario_ids: ['booking'] });
  });

  it("doesn't run a draft with errors", async () => {
    const issue: IssueModel = {
      severity: 'error',
      node: 'greeting',
      function: null,
      message: "Node 'greeting' has no task message.",
    };
    let started = false;
    server.use(
      http.post(`${api}/agents/validate`, () => HttpResponse.json({ issues: [issue] })),
      http.post(`${api}/agents/scheduler/runs`, () => {
        started = true;
        return new HttpResponse(null, { status: 500 });
      }),
      ...scenariosHandlers(),
    );
    await openScenariosTab();

    await userEvent.click(await screen.findByRole('button', { name: 'Run all' }));

    expect(await screen.findByText('Fix the marked errors to run scenarios.')).toBeVisible();
    expect(started).toBe(false);
  });

  it('opens a red result: failures with their reason and quote, a tab per call', async () => {
    server.use(...scenariosHandlers({ ran: true }));
    await openScenariosTab();

    await userEvent.click(
      await screen.findByRole('button', {
        name: 'A caller who wants to cancel: 0/3 passed, open the result',
      }),
    );

    const panel = await screen.findByRole('heading', { name: 'A caller who wants to cancel' });
    expect(panel).toBeVisible();
    expect(screen.getByText('Failed: 0/3 calls passed')).toBeVisible();
    expect(screen.getByText('cancel_booking was never called.')).toBeVisible();
    expect(
      screen.getByText('Agent: Your appointment on Thursday at 10 AM has been cancelled.'),
    ).toBeVisible();
    // The transcript, with the caller's turn.
    expect(screen.getByText('I want to cancel my Thursday appointment.')).toBeVisible();

    await userEvent.click(screen.getByRole('tab', { name: 'Call 3' }));
    expect(screen.getByText(/This call couldn't run/)).toBeVisible();

    await userEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(await screen.findByLabelText('Persona')).toBeVisible();
  });

  it('shows function calls in the transcript', async () => {
    server.use(...scenariosHandlers({ ran: true }));
    await openScenariosTab();

    await userEvent.click(
      await screen.findByRole('button', { name: 'Books a check-up: 3/3 passed, open the result' }),
    );

    expect(await screen.findByText('book_slot')).toBeVisible();
    expect(screen.getByText('→ {"status":"booked"}')).toBeVisible();
  });

  it('asks before deleting a scenario', async () => {
    server.use(...scenariosHandlers());
    await openScenariosTab();

    await userEvent.click(await screen.findByRole('button', { name: 'Delete Books a check-up' }));
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText(/“Books a check-up” will be deleted/)).toBeVisible();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(await screen.findByText('Books a check-up')).toBeVisible();

    // The dialog hides the page until its closing animation ends.
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Books a check-up' }));
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }),
    );
    await vi.waitFor(() => expect(screen.queryByText('Books a check-up')).toBeNull());
    expect(screen.getByText('A caller who wants to cancel')).toBeVisible();
  });

  it('says so when a scenario couldn’t be deleted', async () => {
    server.use(
      http.delete(`${api}/agents/scheduler/scenarios/:scenarioId`, () =>
        HttpResponse.json({}, { status: 500 }),
      ),
      ...scenariosHandlers(),
    );
    await openScenariosTab();

    await userEvent.click(await screen.findByRole('button', { name: 'Delete Books a check-up' }));
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }),
    );

    expect(await screen.findByText('"Books a check-up" couldn\'t be deleted.')).toBeVisible();
  });
});
