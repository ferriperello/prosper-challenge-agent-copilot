import ErrorOutline from '@mui/icons-material/ErrorOutlineOutlined';
import ExpandLess from '@mui/icons-material/ExpandLess';
import ExpandMore from '@mui/icons-material/ExpandMore';
import WarningAmber from '@mui/icons-material/WarningAmber';
import {
  Box,
  ButtonBase,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Typography,
} from '@mui/material';
import { useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useEditorStore } from './editor.store';
import { edgesOf, type Issue, nodesOf, type Selection } from './editor.types';

// Where an issue is: its node and function, or the agent when it names no node.
const location = (issue: Issue) => {
  if (issue.node == null) return 'Agent';
  return [issue.node || 'Unnamed node', issue.function].filter(Boolean).join(' · ');
};

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

// Every error and warning in the draft, always current: live validation refreshes it a
// second after each graph change. Clicking an issue selects its node or edge.
// A collapsible strip under the canvas, with the counts in its header.
export function IssuesPanel() {
  const { issues, graph, nodeIds, select } = useEditorStore(
    useShallow((s) => ({ issues: s.issues, graph: s.graph, nodeIds: s.nodeIds, select: s.select })),
  );
  const [open, setOpen] = useState(true);

  const errors = issues.filter((issue) => issue.severity === 'error');
  const warnings = issues.filter((issue) => issue.severity === 'warning');
  const summary = issues.length
    ? [
        errors.length && plural(errors.length, 'error'),
        warnings.length && plural(warnings.length, 'warning'),
      ]
        .filter(Boolean)
        .join(' · ')
    : 'No issues';

  // The issue's edge if its node has one with that function, else its node; an issue
  // about the agent, or about a node that's gone, clears the selection.
  const selectionFor = (issue: Issue): Selection => {
    // An unnamed node is reported with an empty name, so it compares as ''.
    const index = nodesOf(graph).findIndex((node) => (node.name ?? '') === issue.node);
    if (index === -1) return null;
    const id = nodeIds[index];
    const onEdge = edgesOf(nodesOf(graph)[index]).some((edge) => edge.function === issue.function);
    return issue.function && onEdge
      ? { kind: 'edge', source: id, function: issue.function }
      : { kind: 'node', id };
  };

  return (
    <Box sx={{ borderTop: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
      <ButtonBase
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        sx={{ width: '100%', justifyContent: 'space-between', px: 2, py: 0.75 }}
      >
        <Typography variant="subtitle2" color={errors.length ? 'error' : 'text.secondary'}>
          {summary}
        </Typography>
        {issues.length > 0 && (open ? <ExpandMore /> : <ExpandLess />)}
      </ButtonBase>
      {open && issues.length > 0 && (
        // About four rows, scrolling beyond that.
        <List dense disablePadding sx={{ maxHeight: 160, overflowY: 'auto' }}>
          {[...errors, ...warnings].map((issue) => (
            <ListItemButton
              key={`${issue.node}|${issue.function}|${issue.message}`}
              onClick={() => select(selectionFor(issue))}
            >
              <ListItemIcon sx={{ minWidth: 32 }}>
                {issue.severity === 'error' ? (
                  <ErrorOutline color="error" fontSize="small" />
                ) : (
                  <WarningAmber color="warning" fontSize="small" />
                )}
              </ListItemIcon>
              <ListItemText primary={issue.message} secondary={location(issue)} />
            </ListItemButton>
          ))}
        </List>
      )}
    </Box>
  );
}
