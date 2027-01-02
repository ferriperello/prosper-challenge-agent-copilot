import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { renderApp } from 'tests/render-app';
import { server } from 'tests/setup';
import { copilotHandlers } from '../copilot/copilot.mock';
import { stubEventSource } from '../copilot/event-source.mock';
import { agentsHandlers } from './agents.mock';
import { buildRequest } from './new-agent-dialog';

const api = 'http://localhost:7860';

describe('agents list', () => {
  it('lists the stored agents', async () => {
    server.use(...agentsHandlers());
    renderApp('/');

    expect(await screen.findByText('Prosper Scheduler')).toBeVisible();
  });

  it('opens an agent in the editor', async () => {
    server.use(...agentsHandlers());
    const { router } = renderApp('/');

    await userEvent.click(await screen.findByText('Prosper Scheduler'));

    expect(await screen.findByRole('heading', { name: 'Prosper Scheduler' })).toBeVisible();
    expect(router.state.location.pathname).toBe('/agents/scheduler');
  });

  it('creates an agent and opens its editor', async () => {
    server.use(...agentsHandlers());
    const { router } = renderApp('/');

    await userEvent.click(await screen.findByRole('button', { name: 'New agent' }));
    await userEvent.type(screen.getByLabelText('Name'), 'Dermatology Intake');
    await userEvent.click(screen.getByRole('button', { name: 'Create' }));

    expect(await screen.findByRole('heading', { name: 'Dermatology Intake' })).toBeVisible();
    expect(router.state.location.pathname).toBe('/agents/dermatology-intake');
  });

  it('creates an agent from guidelines, and the Copilot starts building it', async () => {
    const sent: string[] = [];
    stubEventSource();
    server.use(...agentsHandlers(), ...copilotHandlers());
    server.events.on('request:start', async ({ request }) => {
      if (request.url.endsWith('/agents/physio/copilot/messages')) {
        sent.push((await request.clone().json()).text);
      }
    });
    const { router } = renderApp('/');

    await userEvent.click(await screen.findByRole('button', { name: 'New agent' }));
    await userEvent.type(screen.getByLabelText('Name'), 'Physio');
    await userEvent.type(screen.getByLabelText('Guidelines (optional)'), 'Greet callers warmly.');
    await userEvent.click(screen.getByRole('button', { name: 'Create and build' }));

    // The editor opens with the Copilot open, on the round the message started.
    expect(await screen.findByRole('complementary', { name: 'Copilot' })).toBeVisible();
    expect(router.state.location.pathname).toBe('/agents/physio');
    expect(sent).toEqual([buildRequest('Greet callers warmly.')]);
    server.events.removeAllListeners();
    vi.unstubAllGlobals();
  });

  it('retries only the build when the Copilot failed to start, creating no second agent', async () => {
    let creates = 0;
    let builds = 0;
    stubEventSource();
    server.use(
      // The first build request fails, the second goes through to the mock.
      http.post(`${api}/agents/physio/copilot/messages`, () => {
        builds += 1;
        return builds === 1 ? HttpResponse.json({}, { status: 500 }) : undefined;
      }),
      ...agentsHandlers(),
      ...copilotHandlers(),
    );
    server.events.on('request:start', ({ request }) => {
      if (request.method === 'POST' && request.url.endsWith('/agents')) creates += 1;
    });
    const { router } = renderApp('/');

    await userEvent.click(await screen.findByRole('button', { name: 'New agent' }));
    await userEvent.type(screen.getByLabelText('Name'), 'Physio');
    await userEvent.type(screen.getByLabelText('Guidelines (optional)'), 'Greet callers warmly.');
    await userEvent.click(screen.getByRole('button', { name: 'Create and build' }));
    expect(await screen.findByText(/couldn't start building it/)).toBeVisible();

    await userEvent.click(screen.getByRole('button', { name: 'Create and build' }));

    expect(await screen.findByRole('complementary', { name: 'Copilot' })).toBeVisible();
    expect(router.state.location.pathname).toBe('/agents/physio');
    expect({ creates, builds }).toEqual({ creates: 1, builds: 2 });
    server.events.removeAllListeners();
    vi.unstubAllGlobals();
  });

  it("doesn't create an agent without a name", async () => {
    server.use(...agentsHandlers());
    renderApp('/');

    await userEvent.click(await screen.findByRole('button', { name: 'New agent' }));
    await userEvent.type(screen.getByLabelText('Name'), '   ');

    expect(screen.getByRole('button', { name: 'Create' })).toBeDisabled();
  });
});
