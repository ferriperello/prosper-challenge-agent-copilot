import type { ChatStep } from './copilot.types';

const quoted = (value: unknown) => `\`${String(value)}\``;

// The fields an update changes, in words: "task message, tools".
const changed = (args: Record<string, unknown>, skip: string[]) =>
  Object.keys(args)
    .filter((key) => !skip.includes(key) && args[key] !== undefined && args[key] !== null)
    .map((key) => key.replace(/_messages?$/, ' message').replace(/_/g, ' '))
    .join(', ');

// One tool step in words, as the chat lists it: what the Copilot looked at or changed.
export function describeStep(step: ChatStep): string {
  const args = step.arguments ?? {};
  const edge = args.edge as { function?: string } | undefined;
  const node = (args.node as { name?: string } | string | undefined) ?? undefined;
  switch (step.tool) {
    case 'get_graph':
      return 'Read the graph';
    case 'list_tools':
      return 'Read the tool catalog';
    case 'call_stats':
      return 'Read the call funnel';
    case 'list_calls':
      return 'Listed production calls';
    case 'read_call':
      return `Read call ${String(args.call_id)}`;
    case 'list_feedback':
      return 'Read the flagged issues';
    case 'list_scenarios':
      return 'Listed the scenarios';
    case 'write_scenario':
      return `Wrote scenario "${String(args.name)}"`;
    case 'run_scenarios':
      return args.on === 'draft' ? 'Ran scenarios on the draft' : 'Ran scenarios on the proposal';
    case 'propose':
      return 'Proposed the change';
    case 'write_graph':
      return 'Wrote the whole graph';
    case 'add_node':
      return `Added node ${quoted(typeof node === 'object' ? node.name : node)}`;
    case 'update_node': {
      const fields = changed(args, ['node']);
      return `Edited ${quoted(node)}${fields ? `: ${fields}` : ''}`;
    }
    case 'remove_node':
      return `Removed node ${quoted(node)}`;
    case 'add_edge':
      return `Added edge ${quoted(edge?.function)} to ${quoted(node)}`;
    case 'update_edge': {
      const fields = changed(args, ['node', 'function']);
      return `Edited edge ${quoted(args.function)} in ${quoted(node)}${fields ? `: ${fields}` : ''}`;
    }
    case 'remove_edge':
      return `Removed edge ${quoted(args.function)} from ${quoted(node)}`;
    case 'update_agent':
      return `Edited the agent: ${changed(args, [])}`;
    case 'edit_text':
      return node ? `Edited text in ${quoted(node)}` : 'Edited the persona';
    default:
      return step.tool;
  }
}

// A step whose result is a mistake the Copilot will correct, such as an edit that
// didn't apply or a run refused for errors.
export const stepFailed = (step: ChatStep) =>
  typeof step.result === 'object' && step.result !== null && 'error' in step.result;
