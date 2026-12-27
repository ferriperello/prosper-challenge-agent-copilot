import BuildOutlined from '@mui/icons-material/BuildOutlined';
import { Box, Stack, Typography } from '@mui/material';
import { Handle, type NodeProps, Position } from '@xyflow/react';
import { memo } from 'react';
import type { CardNode } from './graph-to-flow';
import { CARD } from './layout';

// The node a live call is in: green with a glow, apart from the indigo selection and the
// red error marks, and bright enough to find on the dark canvas.
export const ACTIVE_COLOR = '#10b981';
const ACTIVE_GLOW = '0 0 0 4px rgba(16, 185, 129, 0.45), 0 0 28px 6px rgba(16, 185, 129, 0.55)';

// A white card: the node's name, the first lines of its prompt, and a wrench with the
// tool count. `memo` skips re-rendering while React Flow passes the same props, which the
// per-node cache in graph-to-flow keeps true for every card you aren't editing.
export const NodeCard = memo(function NodeCard({ data, selected }: NodeProps<CardNode>) {
  const { node, marked, active } = data;
  const prompt = node.task_messages?.[0]?.content;
  const tools = node.tools?.length ?? 0;
  const borderColor = marked
    ? 'error.main'
    : active
      ? ACTIVE_COLOR
      : selected
        ? 'primary.main'
        : 'divider';

  return (
    <Box
      sx={{
        width: CARD.width,
        minHeight: CARD.height,
        bgcolor: 'background.paper',
        position: 'relative',
        border: active ? 3 : selected || marked ? 2 : 1,
        borderColor,
        borderRadius: 2,
        px: 1.5,
        py: 1,
        boxShadow: active ? ACTIVE_GLOW : 'none',
      }}
    >
      {active && (
        <Box
          sx={{
            position: 'absolute',
            top: -11,
            right: 12,
            px: 0.75,
            borderRadius: 1,
            bgcolor: ACTIVE_COLOR,
            color: 'common.white',
            fontSize: 11,
            fontWeight: 600,
            lineHeight: '20px',
          }}
        >
          Live
        </Box>
      )}
      <Handle type="target" position={Position.Left} />
      <Typography variant="subtitle2" noWrap color={node.name ? 'text.primary' : 'text.secondary'}>
        {node.name || 'Unnamed node'}
      </Typography>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{
          display: '-webkit-box',
          WebkitLineClamp: 3,
          WebkitBoxOrient: 'vertical',
          overflow: 'hidden',
        }}
      >
        {typeof prompt === 'string' && prompt ? prompt : 'No prompt yet'}
      </Typography>
      {tools > 0 && (
        <Stack
          direction="row"
          spacing={0.5}
          sx={{ alignItems: 'center', mt: 0.5, color: 'text.secondary' }}
        >
          <BuildOutlined sx={{ fontSize: 14 }} />
          <Typography variant="caption">{tools}</Typography>
        </Stack>
      )}
      <Handle type="source" position={Position.Right} />
    </Box>
  );
});
