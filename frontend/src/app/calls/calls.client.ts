import { useQuery } from '@tanstack/react-query';
import { getFunnelOptions } from 'client/@tanstack/react-query.gen';

// The funnel over an agent's production calls on one saved version, fetched only while
// `enabled`; a null version fetches nothing.
export const useFunnelQuery = (agentId: string, version: number | null, enabled: boolean) =>
  useQuery({
    ...getFunnelOptions({ path: { agent_id: agentId }, query: { version } }),
    enabled: enabled && version !== null,
  });
