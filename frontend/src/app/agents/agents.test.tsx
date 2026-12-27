import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp } from 'tests/render-app';
import { server } from 'tests/setup';
import { agentsHandlers } from './agents.mock';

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

  it("doesn't create an agent without a name", async () => {
    server.use(...agentsHandlers());
    renderApp('/');

    await userEvent.click(await screen.findByRole('button', { name: 'New agent' }));
    await userEvent.type(screen.getByLabelText('Name'), '   ');

    expect(screen.getByRole('button', { name: 'Create' })).toBeDisabled();
  });
});
