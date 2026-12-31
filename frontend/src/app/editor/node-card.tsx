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
// A node where calls ended although it doesn't end the call: amber, apart from the red errors.
export const STRANDED_COLOR = '#f59e0b';
// The calls overlay's count on each card.
const COUNT_COLOR = '#334155';
// A proposal under review: added green, changed amber, removed red and faded.
export const CHANGE_COLORS = { added: '#16a34a', changed: '#d97706', removed: '#dc2626' } as const;
const CHANGE_LABELS = { added: 'Added', changed: 'Changed', removed: 'Removed' } as const;

// A small label on the card's top edge.
const badge = (bgcolor: string) =>
  ({
    position: 'absolute',
    top: -11,
    px: 0.75,
    borderRadius: 1,
    bgcolor,
    color: 'common.white',
    fontSize: 11,
    fontWeight: 600,
    lineHeight: '20px',
    whiteSpace: 'nowrap',
  }) as const;

// A white card: the node's name, the first lines of its prompt, and a wrench with the
// tool count. With the calls overlay on, it shows how many calls reached the node, and
// how many ended there when the node doesn't end the call. `memo` skips re-rendering while React Flow passes the same props, which the
// per-node cache in graph-to-flow keeps true for every card you aren't editing.
export const NodeCard = memo(function NodeCard({ data, selected }: NodeProps<CardNode>) {
  const { node, marked, active, traffic, change } = data;
  const stranded = (traffic?.endedHere ?? 0) > 0;
  const prompt = node.task_messages?.[0]?.content;
  const tools = node.tools?.length ?? 0;
  const borderColor = change
    ? CHANGE_COLORS[change]
    : marked
      ? 'error.main'
      : active
        ? ACTIVE_COLOR
        : selected
          ? 'primary.main'
          : stranded
            ? STRANDED_COLOR
            : 'divider';

  return (
    <Box
      sx={{
        width: CARD.width,
        minHeight: CARD.height,
        bgcolor: 'background.paper',
        position: 'relative',
        border: active ? 3 : change || selected || marked || stranded ? 2 : 1,
        borderStyle: change === 'removed' ? 'dashed' : 'solid',
        opacity: change === 'removed' ? 0.55 : 1,
        outline: change && selected ? 2 : 0,
        outlineColor: 'primary.main',
        outlineOffset: 2,
        borderColor,
        borderRadius: 2,
        px: 1.5,
        py: 1,
        boxShadow: active ? ACTIVE_GLOW : 'none',
      }}
    >
      {active && <Box sx={{ ...badge(ACTIVE_COLOR), right: 12 }}>Live</Box>}
      {change && (
        <Box sx={{ ...badge(CHANGE_COLORS[change]), right: 12 }}>{CHANGE_LABELS[change]}</Box>
      )}
      {traffic && (
        <Box sx={{ ...badge(COUNT_COLOR), left: 12 }}>
          {traffic.calls} {traffic.calls === 1 ? 'call' : 'calls'}
        </Box>
      )}
      {stranded && (
        <Box sx={{ ...badge(STRANDED_COLOR), top: 'auto', bottom: -11, left: 12 }}>
          {traffic?.endedHere} ended here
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
