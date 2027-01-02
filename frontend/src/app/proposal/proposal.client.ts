import { useMutation, useQueryClient } from '@tanstack/react-query';
import { conversationKey } from 'app/copilot';
import { useEditorStore } from 'app/editor';
import { getAgentQueryKey, listScenariosQueryKey } from 'client/@tanstack/react-query.gen';
import { acceptProposal, discardProposal } from 'client/sdk.gen';
import type { ConversationView, ProposalView } from 'client/types.gen';
import type { Layout } from '../editor/editor.types';

// A refusal (409) comes back as an error with the backend's reason, such as a draft that
// changed since the proposal was made.
const refused = (error: unknown) =>
  new Error(
    (error as { detail?: string } | undefined)?.detail ?? "The proposal couldn't be accepted.",
  );

// Accepts the proposal. The backend writes the draft, saves the proposal's scenarios and
// marks the flagged issues it addresses; the editor then takes the new graph into its
// store, with the review's positions for the new nodes and the proposal's for the cards
// it moved. Autosave sends it back, with the same graph the backend has and the new positions.
export const useAcceptMutation = (agentId: string) => {
  const queryClient = useQueryClient();
  const path = { path: { agent_id: agentId } };
  return useMutation({
    mutationFn: async ({ proposal, layout }: { proposal: ProposalView; layout: Layout }) => {
      const { data, error } = await acceptProposal(path);
      if (!data) throw refused(error);
      return { conversation: data, proposal, layout };
    },
    onSuccess: ({ conversation, proposal, layout }) => {
      useEditorStore.getState().setGraph(proposal.graph, layout, proposal.layout);
      useEditorStore.getState().select(null);
      queryClient.setQueryData<ConversationView>(conversationKey(agentId), conversation);
      void queryClient.invalidateQueries({ queryKey: listScenariosQueryKey(path) });
      void queryClient.invalidateQueries({ queryKey: getAgentQueryKey(path) });
    },
  });
};

// Discards the proposal and the scenarios in it; the draft is untouched.
export const useDiscardMutation = (agentId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data } = await discardProposal({ path: { agent_id: agentId }, throwOnError: true });
      return data;
    },
    onSuccess: (conversation: ConversationView) => {
      useEditorStore.getState().select(null);
      queryClient.setQueryData(conversationKey(agentId), conversation);
    },
  });
};
