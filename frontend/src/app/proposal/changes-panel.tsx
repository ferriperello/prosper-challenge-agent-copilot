import {
  Box,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  ListSubheader,
  Typography,
} from '@mui/material';
import { useEditorStore } from 'app/editor';
import type { ProposalView } from 'client/types.gen';
import { CHANGE_COLORS } from '../editor/node-card';
import { changeRows, proposalResults } from './changes';
import type { ReviewGraph } from './review';

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

// How many changes a proposal makes to the graph.
export const changeCount = (proposal: ProposalView) =>
  (proposal.diff.agent?.length ?? 0) +
  (proposal.diff.nodes?.length ?? 0) +
  (proposal.diff.edges?.length ?? 0);

// "3 changes", for the tab's label.
export function ChangesSummary({ proposal }: { proposal: ProposalView }) {
  return (
    <Typography component="span" variant="subtitle2" sx={{ textTransform: 'none' }}>
      {plural(changeCount(proposal), 'change')}
    </Typography>
  );
}

interface ChangesListProps {
  proposal: ProposalView;
  review: ReviewGraph;
  onOpenRun: (runId: string, scenarioId: string) => void;
}

// The strip's Changes tab while a proposal is open: one row per change, such as
// "`offer_times`: task messages changed" or "Edge `go_to_cancel` in `greeting` added";
// clicking a row selects its node or edge. Under the graph changes: the new scenarios,
// and every scenario's latest score on the proposal, each opening its run.
export function ChangesList({ proposal, review, onOpenRun }: ChangesListProps) {
  const select = useEditorStore((s) => s.select);
  const rows = changeRows(proposal, review);
  const results = proposalResults(proposal);
  return (
    <List dense disablePadding>
      {rows.length === 0 && (
        <Typography variant="body2" color="text.secondary" sx={{ px: 2, py: 1 }}>
          No changes to the graph yet.
        </Typography>
      )}
      {rows.map((row) => (
        <ListItemButton key={row.key} onClick={() => select(row.selection)}>
          <ListItemIcon sx={{ minWidth: 20 }}>
            <Box
              sx={{
                width: 10,
                height: 10,
                borderRadius: '50%',
                bgcolor: CHANGE_COLORS[row.change],
              }}
            />
          </ListItemIcon>
          <ListItemText primary={row.text} />
        </ListItemButton>
      ))}
      {proposal.scenarios.length > 0 && <ListSubheader disableSticky>New scenarios</ListSubheader>}
      {proposal.scenarios.map((scenario) => (
        <ListItemText
          key={String(scenario.id)}
          primary={`Scenario added: ${String(scenario.name)}`}
          sx={{ px: 2 }}
        />
      ))}
      {results.length > 0 && <ListSubheader disableSticky>Scenarios on the proposal</ListSubheader>}
      {results.map((result) => (
        <ListItemButton
          key={result.id}
          disabled={!result.run_id}
          onClick={() => result.run_id && onOpenRun(result.run_id, result.id)}
          aria-label={`${result.name}: ${result.score}, open the run`}
        >
          <ListItemText primary={result.name} />
          <Typography
            variant="caption"
            sx={{ fontWeight: 600, color: result.passed ? 'success.main' : 'error.main' }}
          >
            {result.score}
          </Typography>
        </ListItemButton>
      ))}
    </List>
  );
}
