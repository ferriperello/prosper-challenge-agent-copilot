import { act } from '@testing-library/react';
import type { CopilotEvent } from './copilot.types';

// One EventSource the dock opened, with the listeners it added, so a test can play the
// backend's events into it.
export interface Source {
  url: string;
  listeners: Record<string, (event: Event) => void>;
  close: ReturnType<typeof vi.fn>;
}

// Replaces the browser's EventSource, which jsdom doesn't have, with a mock that records
// each one opened. Undo it with `vi.unstubAllGlobals()`.
export function stubEventSource(): Source[] {
  const sources: Source[] = [];
  const EventSourceMock = vi.fn(function (this: Source, url: URL) {
    this.url = String(url);
    this.listeners = {};
    this.close = vi.fn();
    sources.push(this);
    Object.assign(this, {
      addEventListener: (type: string, listener: (event: Event) => void) => {
        this.listeners[type] = listener;
      },
    });
  });
  vi.stubGlobal('EventSource', EventSourceMock);
  return sources;
}

// The backend sends one event on the stream.
export const emit = (source: Source, id: number, type: CopilotEvent['type'], data: object) =>
  act(() =>
    source.listeners[type](
      new MessageEvent(type, { data: JSON.stringify(data), lastEventId: String(id) }),
    ),
  );

// The stream dropped: the browser's own `error` event, with no data.
export const drop = (source: Source) => act(() => source.listeners.error(new Event('error')));
