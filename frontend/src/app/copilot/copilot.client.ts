import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { DraftSync } from 'app/editor';
import {
  getConversationOptions,
  getConversationQueryKey,
  newConversationMutation,
} from 'client/@tanstack/react-query.gen';
import { sendMessage } from 'client/sdk.gen';
import type { ConversationView } from 'client/types.gen';

// The query and mutation options are generated from the backend's OpenAPI description;
// these hooks add the draft's flush and keep the conversation's cache in step.

const path = (agentId: string) => ({ path: { agent_id: agentId } });

export const conversationKey = (agentId: string) => getConversationQueryKey(path(agentId));

// Marks a message on its way, so the editor can lock before the round is stored as running.
export const sendKey = (agentId: string) => ['copilot-send', agentId];

export const useConversationQuery = (agentId: string) =>
  useQuery(getConversationOptions(path(agentId)));

// Sends a message, which starts a round. The draft's pending edits go first, so the
// Copilot reads what the canvas shows. Errors in the draft don't stop it: fixing them
// is a job for the Copilot.
export const useSendMessageMutation = (agentId: string, sync: DraftSync) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: sendKey(agentId),
    mutationFn: async (text: string) => {
      await sync.flush();
      const { data } = await sendMessage({ ...path(agentId), body: { text }, throwOnError: true });
      return data;
    },
    onSuccess: (conversation: ConversationView) =>
      queryClient.setQueryData(conversationKey(agentId), conversation),
  });
};

export const useNewConversationMutation = (agentId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    ...newConversationMutation(),
    onSuccess: (conversation: ConversationView) =>
      queryClient.setQueryData(conversationKey(agentId), conversation),
  });
};
