import DeleteOutline from '@mui/icons-material/DeleteOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  IconButton,
  List,
  ListItem,
  ListItemText,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import type { DraftSync } from 'app/editor';
import type { LastResult, Scenario, ScenarioProgress } from 'client/types.gen';
import { useEffect, useState } from 'react';
import {
  useDeleteScenarioMutation,
  useListScenariosQuery,
  useRefreshScenarios,
  useRunQuery,
  useStartRunMutation,
} from './scenarios.client';

// "2/3": how many of a scenario's calls passed in its last run.
export const score = (outcomes: string[]) =>
  `${outcomes.filter((o) => o === 'passed').length}/${outcomes.length}`;

type ScenariosPanelProps = {
  agentId: string;
  sync: DraftSync;
  // Opens a scenario's result from a run in the right column.
  onOpen: (runId: string, scenarioId: string) => void;
};

// The agent's scenarios, each with its last score, a run button and delete; Run all on
// top. A run tests the draft as the backend holds it, so pending edits are sent first,
// and a draft with errors doesn't run: its errors are marked, as for a test call. While
// the run goes, each scenario shows its calls done; the scores update when it ends.
export function ScenariosPanel({ agentId, sync, onOpen }: ScenariosPanelProps) {
  const { data: scenarios, isError } = useListScenariosQuery(agentId);
  const [runId, setRunId] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Scenario | null>(null);
  const { data: run } = useRunQuery(agentId, runId);
  const startRun = useStartRunMutation(agentId);
  const deleteScenario = useDeleteScenarioMutation(agentId);
  const refreshScenarios = useRefreshScenarios(agentId);

  const running = startRun.isPending || run?.status === 'running';

  // Once the run ends, the list's last results include it.
  // biome-ignore lint/correctness/useExhaustiveDependencies: refresh only when the status changes.
  useEffect(() => {
    if (run && run.status !== 'running') refreshScenarios();
  }, [run?.status]);

  const start = async (scenarioIds?: string[]) => {
    setProblem(null);
    try {
      if (!(await sync.readyForCall())) {
        setProblem('Fix the marked errors to run scenarios.');
        return;
      }
      const started = await startRun.mutateAsync({
        path: { agent_id: agentId },
        body: { scenario_ids: scenarioIds ?? null },
      });
      setRunId(started.id);
    } catch {
      setProblem("The run couldn't start.");
    }
  };

  const progressOf = (scenarioId: string): ScenarioProgress | undefined =>
    run?.status === 'running' ? run.progress.find((p) => p.scenario_id === scenarioId) : undefined;

  if (isError) {
    return <Message>The scenarios couldn't be loaded.</Message>;
  }
  if (!scenarios) return null;

  return (
    <Box>
      <Stack direction="row" spacing={2} sx={{ px: 2, py: 0.5, alignItems: 'center' }}>
        <Button
          size="small"
          startIcon={<PlayArrowOutlined />}
          disabled={running || scenarios.length === 0}
          onClick={() => start()}
        >
          Run all
        </Button>
        <Typography variant="body2" color={problem ? 'error' : 'text.secondary'}>
          {problem ?? runStatus(run?.status, run?.progress, run?.error)}
        </Typography>
      </Stack>
      {scenarios.length === 0 ? (
        <Message>This agent has no scenarios yet.</Message>
      ) : (
        <List dense disablePadding>
          {scenarios.map(({ scenario, last_result }) => (
            <ListItem
              key={scenario.id}
              secondaryAction={
                <Stack direction="row">
                  <Tooltip title="Run">
                    <span>
                      <IconButton
                        size="small"
                        aria-label={`Run ${scenario.name}`}
                        disabled={running}
                        onClick={() => start([scenario.id])}
                      >
                        <PlayArrowOutlined fontSize="small" />
                      </IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title="Delete">
                    <span>
                      <IconButton
                        size="small"
                        aria-label={`Delete ${scenario.name}`}
                        disabled={running}
                        onClick={() => setDeleting(scenario)}
                      >
                        <DeleteOutline fontSize="small" />
                      </IconButton>
                    </span>
                  </Tooltip>
                </Stack>
              }
              sx={{ pr: 12 }}
            >
              <Box sx={{ width: 96, flexShrink: 0 }}>
                <Score
                  name={scenario.name}
                  progress={progressOf(scenario.id)}
                  last={last_result}
                  onOpen={(result) => onOpen(result.run_id, scenario.id)}
                />
              </Box>
              <ListItemText
                primary={scenario.name}
                secondary={scenario.goal}
                slotProps={{ secondary: { noWrap: true } }}
              />
            </ListItem>
          ))}
        </List>
      )}
      <Dialog open={deleting !== null} onClose={() => setDeleting(null)}>
        <DialogTitle>Delete this scenario?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            “{deleting?.name}” will be deleted. This can't be undone.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleting(null)}>Cancel</Button>
          <Button
            color="error"
            onClick={() => {
              if (deleting) {
                deleteScenario.mutate(
                  { path: { agent_id: agentId, scenario_id: deleting.id } },
                  { onError: () => setProblem(`"${deleting.name}" couldn't be deleted.`) },
                );
              }
              setDeleting(null);
            }}
          >
            Delete
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}

const runStatus = (
  status: string | undefined,
  progress: ScenarioProgress[] | undefined,
  error: string | null | undefined,
): string => {
  if (status === 'running' && progress) {
    const done = progress.reduce((sum, p) => sum + p.done, 0);
    const of = progress.reduce((sum, p) => sum + p.of, 0);
    return `Running… ${done} of ${of} calls done`;
  }
  if (status === 'error') return `The run failed: ${error ?? 'unknown error'}`;
  if (status === 'done') return 'Run finished.';
  return 'Each scenario places 3 calls on the draft and passes only if all 3 do.';
};

type ScoreProps = {
  name: string;
  progress?: ScenarioProgress;
  last?: LastResult | null;
  onOpen: (last: LastResult) => void;
};

// A scenario's state: its calls done while it runs, else its last score, which opens the
// result; green when every call passed, red otherwise.
function Score({ name, progress, last, onOpen }: ScoreProps) {
  if (progress) {
    return (
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <CircularProgress size={14} />
        <Typography variant="caption">
          {progress.done}/{progress.of}
        </Typography>
      </Stack>
    );
  }
  if (!last) {
    return (
      <Typography variant="caption" color="text.secondary">
        Not run
      </Typography>
    );
  }
  return (
    <Button
      size="small"
      variant="outlined"
      color={last.passed ? 'success' : 'error'}
      aria-label={`${name}: ${score(last.outcomes)} passed, open the result`}
      onClick={() => onOpen(last)}
    >
      {score(last.outcomes)}
    </Button>
  );
}

function Message({ children }: { children: string }) {
  return (
    <Typography variant="body2" color="text.secondary" sx={{ px: 2, py: 1 }}>
      {children}
    </Typography>
  );
}
