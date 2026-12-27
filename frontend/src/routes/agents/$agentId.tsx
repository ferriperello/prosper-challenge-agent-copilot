import { Box, Typography } from '@mui/material';
import { createFileRoute } from '@tanstack/react-router';
import { useGetAgentSuspenseQuery } from 'app/agents';
import { Canvas, SidePanel, useEditorStore } from 'app/editor';
import { getAgentOptions } from 'client/@tanstack/react-query.gen';
import { useEffect } from 'react';

export const Route = createFileRoute('/agents/$agentId')({
  component: EditorPage,
  loader: ({ context, params }) =>
    context.queryClient.ensureQueryData(getAgentOptions({ path: { agent_id: params.agentId } })),
  errorComponent: () => <Typography sx={{ p: 4 }}>This agent couldn't be loaded.</Typography>,
});

function EditorPage() {
  const { agentId } = Route.useParams();
  const { data: agent } = useGetAgentSuspenseQuery(agentId);
  const loadedId = useEditorStore((s) => s.agentId);
  const name = useEditorStore((s) => s.graph.name);

  // The store becomes this agent's working copy once per opened agent; later refetches
  // don't overwrite edits.
  // biome-ignore lint/correctness/useExhaustiveDependencies: reload only when the agent changes.
  useEffect(() => {
    useEditorStore.getState().load(agent.id, agent.graph, agent.layout, agent.issues);
  }, [agent.id]);

  if (loadedId !== agentId) return null;

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 49px)' }}>
      <Box
        sx={{ px: 2, py: 1, borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper' }}
      >
        <Typography variant="h1" sx={{ fontSize: '1.125rem' }}>
          {name || agent.id}
        </Typography>
      </Box>
      <Box sx={{ flex: 1, display: 'flex', minHeight: 0 }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Canvas key={agentId} />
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
