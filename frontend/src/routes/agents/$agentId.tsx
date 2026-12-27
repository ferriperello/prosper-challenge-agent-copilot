import { Box, Typography } from '@mui/material';
import { createFileRoute } from '@tanstack/react-router';
import { useGetAgentSuspenseQuery } from 'app/agents';
import {
  Canvas,
  DraftSync,
  draftApi,
  IssuesPanel,
  SaveBar,
  SidePanel,
  useEditorStore,
} from 'app/editor';
import { getAgentOptions } from 'client/@tanstack/react-query.gen';
import { useEffect, useState } from 'react';

export const Route = createFileRoute('/agents/$agentId')({
  component: EditorPage,
  // Always fetched, never served from the cache: the draft changes while the editor is open.
  loader: ({ context, params }) =>
    context.queryClient.fetchQuery(getAgentOptions({ path: { agent_id: params.agentId } })),
  errorComponent: () => <Typography sx={{ p: 4 }}>This agent couldn't be loaded.</Typography>,
});

function EditorPage() {
  const { agentId } = Route.useParams();
  const { data: agent } = useGetAgentSuspenseQuery(agentId);
  const loadedId = useEditorStore((s) => s.agentId);
  const name = useEditorStore((s) => s.graph.name);
  const [sync, setSync] = useState<DraftSync | null>(null);

  // The store becomes this agent's working copy once per opened agent; later refetches
  // don't overwrite edits. The sync then keeps the backend's draft in step with it, and
  // sends what's pending when the editor closes.
  // biome-ignore lint/correctness/useExhaustiveDependencies: reload only when the agent changes.
  useEffect(() => {
    useEditorStore.getState().load(agent.id, agent.graph, agent.layout, agent.issues);
    const next = new DraftSync(agent.id, draftApi);
    next.start();
    setSync(next);
    return () => next.stop();
  }, [agent.id]);

  if (loadedId !== agentId || !sync) return null;

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 49px)' }}>
      <Box
        sx={{
          px: 2,
          py: 1,
          borderBottom: 1,
          borderColor: 'divider',
          bgcolor: 'background.paper',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <Typography variant="h1" sx={{ fontSize: '1.125rem' }}>
          {name || agent.id}
        </Typography>
        <SaveBar sync={sync} />
      </Box>
      <Box sx={{ flex: 1, display: 'flex', minHeight: 0 }}>
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          <Box sx={{ flex: 1, minHeight: 0 }}>
            <Canvas key={agentId} />
          </Box>
          <IssuesPanel />
        </Box>
        <Box
          sx={{ width: 380, borderLeft: 1, borderColor: 'divider', bgcolor: 'background.paper' }}
        >
          <SidePanel />
        </Box>
      </Box>
    </Box>
  );
}
