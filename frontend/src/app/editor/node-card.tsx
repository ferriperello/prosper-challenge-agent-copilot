import BuildOutlined from '@mui/icons-material/BuildOutlined';
import { Box, Stack, Typography } from '@mui/material';
import { Handle, type NodeProps, Position } from '@xyflow/react';
import { memo } from 'react';
import type { CardNode } from './graph-to-flow';
import { CARD } from './layout';

// A white card: the node's name, the first lines of its prompt, and a wrench with the
// tool count. `memo` skips re-rendering while React Flow passes the same props, which the
// per-node cache in graph-to-flow keeps true for every card you aren't editing.
export const NodeCard = memo(function NodeCard({ data, selected }: NodeProps<CardNode>) {
  const { node, marked, active } = data;
  const prompt = node.task_messages?.[0]?.content;
  const tools = node.tools?.length ?? 0;
  const borderColor = marked ? 'error.main' : selected || active ? 'primary.main' : 'divider';

  return (
    <Box
      sx={{
        width: CARD.width,
        minHeight: CARD.height,
        bgcolor: 'background.paper',
        border: selected || marked || active ? 2 : 1,
        borderColor,
        borderRadius: 2,
        px: 1.5,
        py: 1,
        boxShadow: active ? '0 0 0 4px rgba(79, 70, 229, 0.18)' : 'none',
      }}
    >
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
