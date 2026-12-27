// What a test call runs: the autosaved draft, or the highest saved version.
export type CallTarget = 'draft' | 'latest';

// The body the runner's POST /start keeps for the session and hands to the bot.
export type CallBody = { agent_id: string; target: CallTarget };

// The server message the bot sends when the call enters a node.
export type NodeChangedMessage = { type: 'node_changed'; node: string };

export const isNodeChanged = (data: unknown): data is NodeChangedMessage =>
  typeof data === 'object' &&
  data !== null &&
  (data as { type?: unknown }).type === 'node_changed' &&
  typeof (data as { node?: unknown }).node === 'string';

// Where a call is, for the panel:
// - idle: no call; checking: validating the draft first; refused: the draft has errors;
// - connecting: from the start request until the bot is ready; live: talking;
// - failed: the call couldn't start or broke off.
export type CallState = 'idle' | 'checking' | 'refused' | 'connecting' | 'live' | 'failed';
