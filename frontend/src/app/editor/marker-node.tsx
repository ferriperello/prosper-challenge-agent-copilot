import { Box } from '@mui/material';
import { Handle, type NodeProps, Position } from '@xyflow/react';
import { memo } from 'react';
import type { MarkerNode } from './graph-to-flow';
import { MARKER } from './layout';

// The Start and End pills. They aren't nodes of the agent: Start points at `initial_node`,
// and every node with `end` points at End.
export const MarkerNodeView = memo(function MarkerNodeView({ data }: NodeProps<MarkerNode>) {
  const start = data.label === 'Start';
  return (
    <Box
      sx={{
        width: MARKER.width,
        height: MARKER.height,
        borderRadius: 999,
        // Start in the accent colour, End in light slate: both filled, so neither reads as a card.
        bgcolor: start ? 'primary.main' : '#e2e8f0',
        color: start ? '#ffffff' : '#0f172a',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontSize: 13,
        fontWeight: 500,
      }}
    >
      {start ? (
        <Handle type="source" position={Position.Right} />
      ) : (
        <Handle type="target" position={Position.Left} />
      )}
      {data.label}
    </Box>
  );
});
