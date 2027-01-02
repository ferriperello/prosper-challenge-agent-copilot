import CallOutlined from '@mui/icons-material/CallOutlined';
import { Box, Button, Stack, Typography } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { createFileRoute } from '@tanstack/react-router';
import { useGetAgentSuspenseQuery } from 'app/agents';
import { CallPanel } from 'app/call';
import { CopilotButton, CopilotDock, useDockOpen, useLiveRound } from 'app/copilot';
import {
  Canvas,
  DraftSync,
  draftApi,
  IssuesList,
  IssuesSummary,
  pendingSave,
  SaveBar,
  SidePanel,
  Strip,
  useEditorStore,
} from 'app/editor';
import {
  ChangesList,
  ChangesSummary,
  ReviewBar,
  ReviewPanel,
  reviewGraph,
  useCopilotRunning,
  useProposal,
} from 'app/proposal';
import { ScenarioResultPanel, ScenariosPanel } from 'app/scenarios';
import { getAgentOptions, getAgentQueryKey } from 'client/@tanstack/react-query.gen';
import { useEffect, useMemo, useState } from 'react';

export const Route = createFileRoute('/agents/$agentId')({
  component: EditorPage,
  // Always fetched, never served from the cache: the draft changes while the editor is open.
  // It waits for the save this agent's last editor left running, or it could load the
  // draft from before it, and autosave would then send the older graph back.
  loader: async ({ context, params }) => {
    await pendingSave(params.agentId);
    return context.queryClient.fetchQuery(getAgentOptions({ path: { agent_id: params.agentId } }));
  },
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

  return <Editor agentId={agentId} sync={sync} versions={agent.versions} />;
}

function Editor({
  agentId,
  sync,
  versions,
}: {
  agentId: string;
  sync: DraftSync;
  versions: number[];
}) {
  const queryClient = useQueryClient();
  const name = useEditorStore((s) => s.graph.name);
  const [calling, setCalling] = useState(false);
  // While a call runs, the canvas shows exactly what runs.
  const [callRunning, setCallRunning] = useState(false);
  // The scenario result open in the right column, from one run.
  const [openResult, setOpenResult] = useState<{ runId: string; scenarioId: string } | null>(null);
  const [copilotOpen, setCopilotOpen] = useDockOpen(agentId);
  const live = useLiveRound(agentId);
  // A scenario result opens in the right column, unless a test call holds it until it's closed.
  const openRun = (runId: string, scenarioId: string) => {
    if (!calling) setOpenResult({ runId, scenarioId });
  };

  // The Copilot's proposal, shown on the canvas as a diff while it's open. The canvas is
  // locked while the Copilot works and while a proposal waits: the draft must stay as
  // the proposal's base until you accept or discard it.
  const proposal = useProposal(agentId);
  const copilotRunning = useCopilotRunning(agentId);
  const layout = useEditorStore((s) => s.layout);
  const review = useMemo(
    () => (proposal ? reviewGraph(proposal, layout) : null),
    [proposal, layout],
  );
  const reviewing = review !== null;
  const lockedByCopilot = copilotRunning || reviewing;
  // A selection names nodes by the draft's ids or the review's, never both: it starts
  // over when the review starts or ends.
  // biome-ignore lint/correctness/useExhaustiveDependencies: clear it each time `reviewing` flips.
  useEffect(() => {
    useEditorStore.getState().select(null);
  }, [reviewing]);
  const issuesView =
    proposal && review
      ? { issues: proposal.issues, graph: review.graph, nodeIds: review.nodeIds }
      : null;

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
        {copilotOpen && (
          <CopilotDock
            agentId={agentId}
            sync={sync}
            live={live}
            onClose={() => setCopilotOpen(false)}
            onOpenRun={openRun}
          />
        )}
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          <Box sx={{ flex: 1, minHeight: 0, position: 'relative' }}>
            <Canvas
              key={agentId}
              agentId={agentId}
              versions={versions}
              readOnly={callRunning || lockedByCopilot}
              view={review}
            />
            {lockedByCopilot && (
              <ReviewBar
                agentId={agentId}
                proposal={proposal}
                running={copilotRunning}
                layout={review?.layout ?? layout}
              />
            )}
            {!copilotOpen && (
              <CopilotButton agentId={agentId} onOpen={() => setCopilotOpen(true)} />
            )}
          </Box>
          <Strip
            tabs={[
              {
                id: 'issues',
                label: <IssuesSummary view={issuesView} />,
                content: <IssuesList view={issuesView} />,
              },
              ...(proposal && review
                ? [
                    {
                      id: 'changes',
                      label: <ChangesSummary proposal={proposal} />,
                      content: (
                        <ChangesList proposal={proposal} review={review} onOpenRun={openRun} />
                      ),
                    },
                  ]
                : []),
              {
                id: 'scenarios',
                label: 'Scenarios',
                content: <ScenariosPanel agentId={agentId} sync={sync} onOpen={openRun} />,
              },
            ]}
          />
        </Box>
        <Box
          sx={{ width: 380, borderLeft: 1, borderColor: 'divider', bgcolor: 'background.paper' }}
        >
          {calling ? (
            <CallPanel
              agentId={agentId}
              sync={sync}
              hasVersions={versions.length > 0}
              onClose={() => setCalling(false)}
              onRunningChange={setCallRunning}
            />
          ) : openResult ? (
            <ScenarioResultPanel
              // A new result starts on its first call.
              key={`${openResult.runId}|${openResult.scenarioId}`}
              agentId={agentId}
              runId={openResult.runId}
              scenarioId={openResult.scenarioId}
              onClose={() => setOpenResult(null)}
            />
          ) : proposal && review ? (
            <ReviewPanel proposal={proposal} review={review} />
          ) : (
            // A native disabled fieldset disables every field in it: while the Copilot works,
            // the draft it started from stays as it was.
            <Box
              component="fieldset"
              disabled={lockedByCopilot}
              sx={{ border: 0, m: 0, p: 0, minWidth: 0, height: '100%' }}
            >
              <SidePanel />
            </Box>
          )}
        </Box>
      </Box>
    </Box>
  );
}
