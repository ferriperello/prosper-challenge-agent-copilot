import CallOutlined from '@mui/icons-material/CallOutlined';
import { Box, Button, Stack, Typography } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { createFileRoute } from '@tanstack/react-router';
import { useGetAgentSuspenseQuery } from 'app/agents';
import { CallPanel } from 'app/call';
import {
  Canvas,
  DraftSync,
  draftApi,
  IssuesPanel,
  SaveBar,
  SidePanel,
  useEditorStore,
} from 'app/editor';
import { getAgentOptions, getAgentQueryKey } from 'client/@tanstack/react-query.gen';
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

  return <Editor agentId={agentId} sync={sync} hasVersions={agent.versions.length > 0} />;
}

function Editor({
  agentId,
  sync,
  hasVersions,
}: {
  agentId: string;
  sync: DraftSync;
  hasVersions: boolean;
}) {
  const queryClient = useQueryClient();
  const name = useEditorStore((s) => s.graph.name);
  const [calling, setCalling] = useState(false);
  // While a call runs, the canvas shows exactly what runs.
  const [callRunning, setCallRunning] = useState(false);

  const refreshAgent = () =>
    queryClient.invalidateQueries({ queryKey: getAgentQueryKey({ path: { agent_id: agentId } }) });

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
          {name || agentId}
        </Typography>
        <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
          <SaveBar sync={sync} onSaved={refreshAgent} />
          <Button
            variant="outlined"
            size="small"
            startIcon={<CallOutlined />}
            disabled={calling}
            onClick={() => setCalling(true)}
          >
            Test call
          </Button>
        </Stack>
      </Box>
      <Box sx={{ flex: 1, display: 'flex', minHeight: 0 }}>
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          <Box sx={{ flex: 1, minHeight: 0 }}>
            <Canvas key={agentId} readOnly={callRunning} />
          </Box>
          <IssuesPanel />
        </Box>
        <Box
          sx={{ width: 380, borderLeft: 1, borderColor: 'divider', bgcolor: 'background.paper' }}
        >
          {calling ? (
            <CallPanel
              agentId={agentId}
              sync={sync}
              hasVersions={hasVersions}
              onClose={() => setCalling(false)}
              onRunningChange={setCallRunning}
            />
          ) : (
            <SidePanel />
          )}
        </Box>
      </Box>
    </Box>
  );
}
