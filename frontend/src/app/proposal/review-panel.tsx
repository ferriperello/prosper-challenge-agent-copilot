import { Box, Chip, Stack, Typography } from '@mui/material';
import { CopilotText } from 'app/copilot';
import { useEditorStore } from 'app/editor';
import type { FieldChange, ProposalView } from 'client/types.gen';
import { type Change, edgeKey, edgesOf, functionOf, nodesOf } from '../editor/editor.types';
import { CHANGE_COLORS } from '../editor/node-card';
import { asText, FieldDiff } from './field-diff';
import type { ReviewGraph } from './review';

const CHANGE_LABELS: Record<Change, string> = {
  added: 'Added',
  changed: 'Changed',
  removed: 'Removed',
};

interface ReviewPanelProps {
  proposal: ProposalView;
  review: ReviewGraph;
}

// The side panel while a proposal is open, read-only: for the selected node or edge,
// each changed field before and after; with nothing selected, the proposal's summary
// and the agent's changed fields.
export function ReviewPanel({ proposal, review }: ReviewPanelProps) {
  const selection = useEditorStore((s) => s.selection);
  const index = selection
    ? review.nodeIds.indexOf(selection.kind === 'node' ? selection.id : selection.source)
    : -1;
  const node = index >= 0 ? nodesOf(review.graph)[index] : undefined;
  const nodeId = index >= 0 ? review.nodeIds[index] : '';
  const name = node?.name ?? '';

  if (!selection || !node) {
    return (
      <Box sx={{ p: 2, overflowY: 'auto', height: '100%' }}>
        <Typography variant="h2" sx={{ fontSize: '1rem', fontWeight: 600, mb: 1 }}>
          Copilot proposal
        </Typography>
        {proposal.summary ? (
          <CopilotText text={proposal.summary} />
        ) : (
          <Typography variant="body2" color="text.secondary">
            The Copilot hasn't proposed this change yet.
          </Typography>
        )}
        {(proposal.diff.agent ?? []).map((change) => (
          <FieldDiff key={change.field} change={change} />
        ))}
        <Typography variant="caption" color="text.secondary">
          Select a card, an edge or a row in Changes to see what changed in it.
        </Typography>
      </Box>
    );
  }

  if (selection.kind === 'node') {
    const change = review.changes.nodes[nodeId];
    const entry = (proposal.diff.nodes ?? []).find(
      (n) => n.node === name && (n.change === 'removed') === (change === 'removed'),
    );
    return (
      <Detail
        title={name || 'Unnamed node'}
        change={change}
        renamedFrom={entry?.renamed_from}
        fields={entry?.fields ?? []}
        content={asText(node.task_messages)}
      />
    );
  }

  const edge = edgesOf(node).find((e) => functionOf(e) === selection.function);
  const change = review.changes.edges[edgeKey(nodeId, selection.function)];
  const entry = (proposal.diff.edges ?? []).find(
    (e) => e.node === name && e.function === selection.function,
  );
  return (
    <Detail
      title={`${selection.function} in ${name}`}
      change={change}
      renamedFrom={entry?.renamed_from}
      fields={entry?.fields ?? []}
      content={edge ? `${edge.description ?? ''} → ${edge.target ?? ''}` : ''}
    />
  );
}

interface DetailProps {
  title: string;
  change: Change | undefined;
  renamedFrom?: string | null;
  fields: FieldChange[];
  // What it holds, for a node or edge added, removed or unchanged.
  content: string;
}

function Detail({ title, change, renamedFrom, fields, content }: DetailProps) {
  return (
    <Box sx={{ p: 2, overflowY: 'auto', height: '100%' }}>
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1, mb: 1 }}>
        <Typography variant="h2" sx={{ fontSize: '1rem', fontWeight: 600 }}>
          {title}
        </Typography>
        {change && (
          <Chip
            size="small"
            label={CHANGE_LABELS[change]}
            sx={{ bgcolor: CHANGE_COLORS[change], color: 'common.white' }}
          />
        )}
      </Stack>
      {renamedFrom && (
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          Renamed from <code>{renamedFrom}</code>
        </Typography>
      )}
      {fields.map((field) => (
        <FieldDiff key={field.field} change={field} />
      ))}
      {fields.length === 0 && (
        <>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
            {change === 'added'
              ? 'New in this proposal.'
              : change === 'removed'
                ? 'Removed by this proposal.'
                : renamedFrom
                  ? 'Only renamed.'
                  : 'Not changed by this proposal.'}
          </Typography>
          {content && (
            <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
              {content}
            </Typography>
          )}
        </>
      )}
    </Box>
  );
}
