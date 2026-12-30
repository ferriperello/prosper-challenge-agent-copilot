import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  deleteScenarioMutation,
  getRunOptions,
  listScenariosOptions,
  listScenariosQueryKey,
  startRunMutation,
} from 'client/@tanstack/react-query.gen';
import type { ScenarioRun } from 'client/types.gen';

// How often a running run is fetched again for its progress.
export const RUN_POLL_MS = 2000;

const scenariosKey = (agentId: string) => listScenariosQueryKey({ path: { agent_id: agentId } });

export const useListScenariosQuery = (agentId: string) =>
  useQuery(listScenariosOptions({ path: { agent_id: agentId } }));

// A run, fetched again every 2 s while it's running. A finished run never changes, so
// it's never fetched again; and the run the start answered with is fresh until the
// first poll.
export const useRunQuery = (agentId: string, runId: string | null) =>
  useQuery({
    ...getRunOptions({ path: { agent_id: agentId, run_id: runId ?? '' } }),
    enabled: runId !== null,
    staleTime: (query) =>
      query.state.data?.status === 'running' ? RUN_POLL_MS : Number.POSITIVE_INFINITY,
    refetchInterval: (query) => (query.state.data?.status === 'running' ? RUN_POLL_MS : false),
  });

export const useStartRunMutation = (agentId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    ...startRunMutation(),
    onSuccess: (run: ScenarioRun) =>
      queryClient.setQueryData(
        getRunOptions({ path: { agent_id: agentId, run_id: run.id } }).queryKey,
        run,
      ),
  });
};

export const useDeleteScenarioMutation = (agentId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteScenarioMutation(),
    onSettled: () => queryClient.invalidateQueries({ queryKey: scenariosKey(agentId) }),
  });
};

// The scenario list's last results come from finished runs, so it's fetched again
// when a run ends.
export const useRefreshScenarios = (agentId: string) => {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: scenariosKey(agentId) });
};
