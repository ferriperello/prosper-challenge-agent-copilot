import { useIsMutating } from '@tanstack/react-query';
import { sendKey, useConversationQuery } from 'app/copilot';
import type { ProposalView } from 'client/types.gen';

// The agent's open proposal, from the Copilot's conversation, or null. During a round it
// follows the proposal edit by edit: `useLiveRound` loads the conversation again on each
// `edit` event, at most once a second.
export function useProposal(agentId: string): ProposalView | null {
  return useConversationQuery(agentId).data?.proposal ?? null;
}

// Whether the Copilot is working on a round, or a message that starts one is on its way:
// an edit in that gap would change the draft under the Copilot.
export function useCopilotRunning(agentId: string): boolean {
  const sending = useIsMutating({ mutationKey: sendKey(agentId) }) > 0;
  return useConversationQuery(agentId).data?.status === 'running' || sending;
}
