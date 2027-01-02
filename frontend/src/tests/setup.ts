import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, vi } from 'vitest';

// jsdom has no scrolling; the router scrolls to the top on every navigation.
window.scrollTo = vi.fn() as typeof window.scrollTo;

// jsdom doesn't lay anything out; React Flow measures nodes with these.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
window.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
class DOMMatrixReadOnlyStub {
  m22: number;
  constructor(transform?: string) {
    const scale = transform?.match(/scale\(([^)]+)\)/)?.[1];
    this.m22 = scale ? Number(scale) : 1;
  }
}
window.DOMMatrixReadOnly = DOMMatrixReadOnlyStub as unknown as typeof DOMMatrixReadOnly;

// jsdom can't make URLs for Blobs; Pipecat's WebRTC transport makes one for its audio
// worklet as soon as it's imported. No test plays audio.
URL.createObjectURL = vi.fn(() => 'blob:stub');

// jsdom has no canvas and logs "Not implemented" on each getContext call; a module
// that measures text calls it. Returning null is what a browser with no canvas does.
HTMLCanvasElement.prototype.getContext = vi.fn(
  () => null,
) as typeof HTMLCanvasElement.prototype.getContext;

// One MSW server for every test; each test adds its handlers with `server.use(...)`.
export const server = setupServer();

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
// Unmount first: an editor sends its pending draft as it closes, to the test's handlers.
afterEach(() => {
  cleanup();
  server.resetHandlers();
});
afterAll(() => server.close());
