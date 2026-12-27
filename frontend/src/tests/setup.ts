import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, vi } from 'vitest';

// jsdom has no scrolling; the router scrolls to the top on every navigation.
window.scrollTo = vi.fn() as typeof window.scrollTo;

// One MSW server for every test; each test adds its handlers with `server.use(...)`.
export const server = setupServer();

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  cleanup();
});
afterAll(() => server.close());
