import { useMutation, useQueryClient, useSuspenseQuery } from '@tanstack/react-query';
import {
  createAgentMutation,
  getAgentOptions,
  listAgentsOptions,
  listAgentsQueryKey,
  sendMessageMutation,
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

// Asks the Copilot to build a new agent: its first message. The agent has no draft
// edits yet, so there's nothing to flush first.
export const useStartBuildMutation = () => useMutation(sendMessageMutation());
