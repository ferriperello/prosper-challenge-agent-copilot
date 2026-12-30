import ErrorOutline from '@mui/icons-material/ErrorOutlineOutlined';
import WarningAmber from '@mui/icons-material/WarningAmber';
import { List, ListItemButton, ListItemIcon, ListItemText, Typography } from '@mui/material';
import { useShallow } from 'zustand/react/shallow';
import { useEditorStore } from './editor.store';
import { edgesOf, functionOf, type Issue, nodesOf, type Selection } from './editor.types';

// Where an issue is: its node and function, or the agent when it names no node.
const location = (issue: Issue) => {
  if (issue.node == null) return 'Agent';
  return [issue.node || 'Unnamed node', issue.function].filter(Boolean).join(' · ');
};

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

// The draft's issue counts, such as "2 errors · 1 warning", for the strip's tab.
export function IssuesSummary() {
  const issues = useEditorStore((s) => s.issues);
  const errors = issues.filter((issue) => issue.severity === 'error').length;
  const warnings = issues.length - errors;
  const text = issues.length
    ? [errors && plural(errors, 'error'), warnings && plural(warnings, 'warning')]
        .filter(Boolean)
        .join(' · ')
    : 'No issues';
  return (
    <Typography
      component="span"
      variant="subtitle2"
      color={errors ? 'error' : 'inherit'}
      sx={{ textTransform: 'none' }}
    >
      {text}
    </Typography>
  );
}

// Every error and warning in the draft, always current: live validation refreshes it a
// second after each graph change. Clicking an issue selects its node or edge.
export function IssuesList() {
  const { issues, graph, nodeIds, select } = useEditorStore(
    useShallow((s) => ({ issues: s.issues, graph: s.graph, nodeIds: s.nodeIds, select: s.select })),
  );

  const errors = issues.filter((issue) => issue.severity === 'error');
  const warnings = issues.filter((issue) => issue.severity === 'warning');

  // The issue's edge if its node has one with that function, else its node; an issue
  // about the agent, or about a node that's gone, clears the selection.
  const selectionFor = (issue: Issue): Selection => {
    // An unnamed node is reported with an empty name, so it compares as ''.
    const index = nodesOf(graph).findIndex((node) => (node.name ?? '') === issue.node);
    if (index === -1) return null;
    const id = nodeIds[index];
    // An edge with no function is reported with the function '', as the canvas names it.
    const onEdge = edgesOf(nodesOf(graph)[index]).some(
      (edge) => functionOf(edge) === issue.function,
    );
    return issue.function != null && onEdge
      ? { kind: 'edge', source: id, function: issue.function }
      : { kind: 'node', id };
  };

  if (issues.length === 0) {
    return (
      <Typography variant="body2" color="text.secondary" sx={{ px: 2, py: 1 }}>
        The draft has no errors or warnings.
      </Typography>
    );
  }
  return (
    <List dense disablePadding>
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
  );
}
