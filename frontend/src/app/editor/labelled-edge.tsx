import { Box } from '@mui/material';
import { BaseEdge, EdgeLabelRenderer, type EdgeProps, getBezierPath } from '@xyflow/react';
import { memo } from 'react';
import type { Change } from './editor.types';
import {
  EDGE_COLOR,
  EDGE_MARKED_COLOR,
  EDGE_SELECTED_COLOR,
  type EdgeTraffic,
  edgeWidth,
} from './graph-to-flow';
import { CHANGE_COLORS } from './node-card';

// An edge with its condition as a small HTML label, wrapped to two lines, so long
// descriptions stay readable instead of running across the canvas. With the calls
// overlay on, the label leads with the edge's call count, the stroke grows with its
// share of calls, and an edge no call took is faded and dashed. The Start and End
// edges use it too, with no condition.
export const LabelledEdge = memo(function LabelledEdge(props: EdgeProps) {
  const [path, labelX, labelY] = getBezierPath(props);
  const { label, selected, markerEnd, style, data } = props;
  // A mark from a refused Save wins over the selection, so the error stays visible.
  const marked = Boolean(data?.marked);
  const traffic = (data?.traffic as EdgeTraffic | null | undefined) ?? null;
  const change = data?.change as Change | undefined;
  // A removed edge, under review, is faded and dashed like an unused one.
  const unused = traffic?.count === 0 || change === 'removed';
  const stroke = change
    ? CHANGE_COLORS[change]
    : marked
      ? EDGE_MARKED_COLOR
      : selected
        ? EDGE_SELECTED_COLOR
        : EDGE_COLOR;
  const width = edgeWidth(traffic);
  return (
    <>
      <BaseEdge
        path={path}
        markerEnd={markerEnd}
        style={{
          ...style,
          stroke,
          strokeWidth: traffic ? width : selected || marked || change ? 2.5 : 2,
          opacity: unused ? 0.4 : 1,
          strokeDasharray: unused ? '6 4' : undefined,
        }}
      />
      {(label || traffic) && (
        <EdgeLabelRenderer>
          <Box
            className="nodrag nopan"
            sx={{
              position: 'absolute',
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              pointerEvents: 'all',
              maxWidth: 180,
              px: 1,
              py: 0.25,
              fontSize: 11,
              lineHeight: 1.35,
              color: 'text.secondary',
              bgcolor: 'background.paper',
              border: marked || change ? 2 : 1,
              borderColor: selected
                ? 'primary.main'
                : change
                  ? CHANGE_COLORS[change]
                  : marked
                    ? 'error.main'
                    : 'divider',
              borderRadius: 1,
              opacity: unused ? 0.6 : 1,
              display: '-webkit-box',
              WebkitLineClamp: 2,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
            }}
          >
            {traffic && (
              <Box component="strong" sx={{ color: 'text.primary' }}>
                {traffic.count}
                {label ? ' · ' : ''}
              </Box>
            )}
            {label}
          </Box>
        </EdgeLabelRenderer>
      )}
    </>
  );
});
