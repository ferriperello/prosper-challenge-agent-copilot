import type { TransportState } from '@pipecat-ai/client-js';
import { RTVIEvent } from '@pipecat-ai/client-js';
import {
  usePipecatClient,
  usePipecatClientTransportState,
  useRTVIClientEvent,
} from '@pipecat-ai/client-react';
import { apiUrl } from 'app/api';
import { type DraftSync, useEditorStore } from 'app/editor';
import { useCallback, useEffect, useState } from 'react';
import { type CallBody, type CallState, type CallTarget, isNodeChanged } from './call.types';

const CONNECTING: TransportState[] = [
  'initializing',
  'initialized',
  'authenticating',
  'authenticated',
  'connecting',
  'connected',
];

// Starts and ends a test call for the open agent:
// - before a call on the draft: flush, validate, and refuse with marks on errors;
//   a saved version was validated when it was saved, so "latest" starts at once;
// - start: POST /start with {transport: 'webrtc', body: {agent_id, target}};
// - each node_changed message sets the store's active node, which the canvas highlights;
// - when the call ends, the active node clears.
export function useTestCall(agentId: string, sync: DraftSync) {
  const client = usePipecatClient();
  const transport = usePipecatClientTransportState();
  const setActiveNode = useEditorStore((s) => s.setActiveNode);
  // What happened before the transport took over: the check, a refusal or a failure.
  const [phase, setPhase] = useState<'idle' | 'checking' | 'refused' | 'failed'>('idle');
  const [error, setError] = useState<string | null>(null);

  useRTVIClientEvent(
    RTVIEvent.ServerMessage,
    useCallback(
      (data: unknown) => isNodeChanged(data) && setActiveNode(data.node),
      [setActiveNode],
    ),
  );
  useRTVIClientEvent(
    RTVIEvent.Disconnected,
    useCallback(() => setActiveNode(null), [setActiveNode]),
  );
  // Leaving the editor ends the call.
  useEffect(
    () => () => {
      void client?.disconnect();
      setActiveNode(null);
    },
    [client, setActiveNode],
  );

  const start = async (target: CallTarget) => {
    if (!client) return;
    setError(null);
    try {
      if (target === 'draft') {
        setPhase('checking');
        if (!(await sync.readyForCall())) {
          setPhase('refused');
          return;
        }
      }
      setPhase('idle');
      const body: CallBody = { agent_id: agentId, target };
      await client.startBotAndConnect({
        endpoint: `${apiUrl}/start`,
        requestData: { transport: 'webrtc', body },
      });
    } catch (e) {
      setPhase('failed');
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const stop = async () => {
    await client?.disconnect();
  };

  const state: CallState =
    phase !== 'idle'
      ? phase
      : transport === 'ready'
        ? 'live'
        : CONNECTING.includes(transport)
          ? 'connecting'
          : transport === 'error'
            ? 'failed'
            : 'idle';

  return { state, error, start, stop };
}
