import { saveDraft, saveVersion, validateGraph } from 'client/sdk.gen';
import type { DraftApi } from './draft-sync';

// The sync's backend calls, made with the generated client.
export const draftApi: DraftApi = {
  saveDraft: async (agentId, body) => {
    const { data } = await saveDraft({ path: { agent_id: agentId }, body, throwOnError: true });
    return data.issues;
  },

  validate: async (graph) => {
    const { data } = await validateGraph({ body: { graph }, throwOnError: true });
    return data.issues;
  },

  // A refusal (422) is an answer, not a failure: it carries the issues to mark.
  saveVersion: async (agentId) => {
    const { data, error, response } = await saveVersion({ path: { agent_id: agentId } });
    if (data) return data;
    if (response?.status === 422 && error) return error;
    throw new Error(`Saving a version failed with status ${response?.status}.`);
  },
};
