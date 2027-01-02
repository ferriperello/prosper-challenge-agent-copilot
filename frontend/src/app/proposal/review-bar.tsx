import { Alert, Box, Button, CircularProgress, Stack, Typography } from '@mui/material';
import type { ProposalView } from 'client/types.gen';
import type { Layout } from '../editor/editor.types';
import { proposalResults } from './changes';
import { changeCount } from './changes-panel';
import { useAcceptMutation, useDiscardMutation } from './proposal.client';

interface ReviewBarProps {
  agentId: string;
  proposal: ProposalView | null;
  // The Copilot is still working: the proposal may still change.
  running: boolean;
  // The review's positions, kept for the new nodes on Accept.
  layout: Layout;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

// A bar across the top of the canvas while the Copilot works or a proposal waits: what
// the proposal changes and how its scenarios did, with Discard and Accept. It also says
// why the canvas is locked.
export function ReviewBar({ agentId, proposal, running, layout }: ReviewBarProps) {
  const accept = useAcceptMutation(agentId);
  const discard = useDiscardMutation(agentId);
  const results = proposal ? proposalResults(proposal) : [];
  const passed = results.filter((r) => r.passed).length;
  const busy = running || accept.isPending || discard.isPending;

  const summary = running
    ? proposal
      ? `The Copilot is working on its proposal: ${plural(changeCount(proposal), 'change')} so far`
      : 'The Copilot is working. The canvas is locked until it finishes.'
    : proposal
      ? [
          `Copilot proposal: ${plural(changeCount(proposal), 'change')}`,
          results.length > 0 && `${passed} of ${results.length} scenarios pass`,
          // An edit drops the scores of the graph before it, so none means untested.
          results.length === 0 &&
            changeCount(proposal) > 0 &&
            'no scenarios run since the last change',
        ]
          .filter(Boolean)
          .join(' · ')
      : '';

  return (
    <Box
      role="region"
      aria-label="Proposal review"
      sx={{
        position: 'absolute',
        top: 12,
        left: '50%',
        transform: 'translateX(-50%)',
        zIndex: 5,
        maxWidth: 'calc(100% - 24px)',
      }}
    >
      <Stack
        direction="row"
        sx={{
          alignItems: 'center',
          gap: 1.5,
          px: 2,
          py: 1,
          borderRadius: 2,
          bgcolor: 'background.paper',
          boxShadow: 3,
        }}
      >
        {running && <CircularProgress size={16} />}
        <Typography variant="body2">{summary}</Typography>
        {proposal && (
          <>
            <Button
              size="small"
              disabled={busy}
              onClick={() => {
                accept.reset();
                discard.mutate();
              }}
            >
              Discard
            </Button>
            <Button
              size="small"
              variant="contained"
              disabled={busy}
              onClick={() => {
                discard.reset();
                accept.mutate({ proposal, layout });
              }}
            >
              Accept
            </Button>
          </>
        )}
      </Stack>
      {accept.isError && (
        <Alert severity="error" sx={{ mt: 1 }}>
          {accept.error.message}
        </Alert>
      )}
      {discard.isError && (
        <Alert severity="error" sx={{ mt: 1 }}>
          The proposal couldn't be discarded.
        </Alert>
      )}
    </Box>
  );
}
