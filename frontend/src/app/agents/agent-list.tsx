import { Card, CardActionArea, CardContent, Stack, Typography } from '@mui/material';
import { createLink } from '@tanstack/react-router';
import { useListAgentsSuspenseQuery } from './agents.client';

// A card area that navigates like a router link, with typed `to` and `params`.
const CardLink = createLink(CardActionArea);

export function AgentList() {
  const { data: agents } = useListAgentsSuspenseQuery();

  if (agents.length === 0) {
    return <Typography color="text.secondary">No agents yet. Create one to start.</Typography>;
  }

  return (
    <Stack spacing={1.5}>
      {agents.map((agent) => (
        <Card key={agent.id}>
          <CardLink to="/agents/$agentId" params={{ agentId: agent.id }}>
            <CardContent>
              <Typography variant="h2">{agent.name}</Typography>
              <Typography variant="body2" color="text.secondary">
                {agent.id}
              </Typography>
            </CardContent>
          </CardLink>
        </Card>
      ))}
    </Stack>
  );
}
