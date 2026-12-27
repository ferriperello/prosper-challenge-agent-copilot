import { Button, Container, Stack, Typography } from '@mui/material';
import { createFileRoute } from '@tanstack/react-router';
import { AgentList, NewAgentDialog } from 'app/agents';
import { listAgentsOptions } from 'client/@tanstack/react-query.gen';
import { useState } from 'react';

export const Route = createFileRoute('/')({
  component: AgentsPage,
  loader: ({ context }) => context.queryClient.ensureQueryData(listAgentsOptions()),
});

function AgentsPage() {
  const [creating, setCreating] = useState(false);

  return (
    <Container maxWidth="sm" sx={{ py: 4 }}>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
        <Typography variant="h1">Agents</Typography>
        <Button variant="contained" onClick={() => setCreating(true)}>
          New agent
        </Button>
      </Stack>
      <AgentList />
      <NewAgentDialog open={creating} onClose={() => setCreating(false)} />
    </Container>
  );
}
