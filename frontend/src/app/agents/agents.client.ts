import { useMutation, useQueryClient, useSuspenseQuery } from '@tanstack/react-query';
import {
  createAgentMutation,
  getAgentOptions,
  listAgentsOptions,
  listAgentsQueryKey,
} from 'client/@tanstack/react-query.gen';

// The query and mutation options are generated from the backend's OpenAPI description;
// these hooks only add what the generator can't know, such as which lists to refresh.

export const useListAgentsSuspenseQuery = () => useSuspenseQuery(listAgentsOptions());

export const useGetAgentSuspenseQuery = (agentId: string) =>
  useSuspenseQuery(getAgentOptions({ path: { agent_id: agentId } }));

export const useCreateAgentMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    ...createAgentMutation(),
    onSettled: () => queryClient.invalidateQueries({ queryKey: listAgentsQueryKey() }),
  });
};
