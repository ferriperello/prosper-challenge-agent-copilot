import { Box, Typography } from '@mui/material';
import { createFileRoute } from '@tanstack/react-router';
import { useGetAgentSuspenseQuery } from 'app/agents';
import { getAgentOptions } from 'client/@tanstack/react-query.gen';

export const Route = createFileRoute('/agents/$agentId')({
  component: EditorPage,
  loader: ({ context, params }) =>
    context.queryClient.ensureQueryData(getAgentOptions({ path: { agent_id: params.agentId } })),
  errorComponent: () => <Typography sx={{ p: 4 }}>This agent couldn't be loaded.</Typography>,
});

function EditorPage() {
  const { agentId } = Route.useParams();
  const { data: agent } = useGetAgentSuspenseQuery(agentId);

  return (
    <Box sx={{ p: 3 }}>
      <Typography variant="h1">{agent.graph.name ?? agent.id}</Typography>
    </Box>
  );
}
