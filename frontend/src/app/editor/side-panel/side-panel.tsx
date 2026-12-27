import { Box } from '@mui/material';
import { useEditorStore } from '../editor.store';
import { AgentPanel } from './agent-panel';
import { EdgePanel } from './edge-panel';
import { NodePanel } from './node-panel';

// The panel beside the canvas, for the selection: a node, an edge, or the agent itself.
// Each field writes to the store as you type, through an action; names that other parts
// of the graph refer to commit on blur or Enter, because a rename rewrites references.
export function SidePanel() {
  const selection = useEditorStore((s) => s.selection);
  return (
    <Box sx={{ p: 2, overflowY: 'auto', height: '100%' }}>
      {selection?.kind === 'node' ? (
        // `key` remounts the panel per selection, so a half-typed name never carries over.
        <NodePanel key={selection.id} id={selection.id} />
      ) : selection?.kind === 'edge' ? (
        <EdgePanel key={`${selection.source}:${selection.function}`} {...selection} />
      ) : (
        <AgentPanel />
      )}
    </Box>
  );
}
