import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { conversationKey, useConversationQuery } from './copilot.client';
import type { LiveRound } from './copilot.types';
import { applyEvent, emptyRound, followRound } from './copilot-feed';

// How often, at most, an edit during a round loads the proposal again.
export const PROPOSAL_REFRESH_MS = 1000;
export const RETRY_MAX_MS = 30_000;

// The wait before following again after `drops` drops in a row: none after the first, then
// 1 s, 2 s, 4 s… up to 30 s, so a backend that's down isn't asked again at once, forever.
export const retryDelay = (drops: number) =>
  drops <= 1 ? 0 : Math.min(1000 * 2 ** (drops - 2), RETRY_MAX_MS);

// Calls `run` at once, then at most once per `ms`: a call inside the wait runs once at its end.
function throttle(run: () => void, ms: number) {
  let last = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  return {
    call() {
      const wait = last + ms - Date.now();
      if (wait <= 0) {
        last = Date.now();
        run();
      } else if (timer === undefined) {
        timer = setTimeout(() => {
          timer = undefined;
          last = Date.now();
          run();
        }, wait);
      }
    },
    cancel() {
      clearTimeout(timer);
      timer = undefined;
    },
  };
}

// The round going on, from its events, while the conversation is running. The stored
// conversation gets the Copilot's turn only when the round ends; so while it runs, the
// round is followed from its first event, which the backend replays after a reopen.
// When it ends, the conversation is loaded again and the live round is dropped.
// Each edit also loads the conversation again, at most once a second, so the canvas
// follows the proposal as it changes.
export function useLiveRound(agentId: string): LiveRound | null {
  const queryClient = useQueryClient();
  const { data } = useConversationQuery(agentId);
  const running = data?.status === 'running';
  const [live, setLive] = useState<LiveRound | null>(null);
  // Bumped when the stream drops mid-round, to follow again from the last event.
  const [attempt, setAttempt] = useState(0);
  const lastId = useRef(0);
  // Drops since the last event.
  const drops = useRef(0);

  // biome-ignore lint/correctness/useExhaustiveDependencies: `attempt` re-runs it after a drop.
  useEffect(() => {
    if (!running) {
      setLive(null);
      lastId.current = 0;
      return;
    }
    const reload = () => queryClient.invalidateQueries({ queryKey: conversationKey(agentId) });
    const reloadSoon = throttle(reload, PROPOSAL_REFRESH_MS);
    let retry: ReturnType<typeof setTimeout> | undefined;
    const stop = followRound(agentId, lastId.current, {
      onEvent: (event) => {
        drops.current = 0;
        lastId.current = event.id;
        setLive((round) => applyEvent(round ?? emptyRound(), event));
        if (event.type === 'edit') reloadSoon.call();
        if (event.type === 'round_done' || event.type === 'error') {
          reloadSoon.cancel();
          void reload();
        }
      },
      onLost: () => {
        drops.current += 1;
        retry = setTimeout(
          () => void reload().then(() => setAttempt((n) => n + 1)),
          retryDelay(drops.current),
        );
      },
    });
    return () => {
      reloadSoon.cancel();
      clearTimeout(retry);
      stop();
    };
  }, [agentId, running, attempt, queryClient]);

  return running ? (live ?? emptyRound()) : null;
}
