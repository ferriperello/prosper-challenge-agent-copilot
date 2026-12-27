import { Box } from '@mui/material';
import { BaseEdge, EdgeLabelRenderer, type EdgeProps, getBezierPath } from '@xyflow/react';
import { memo } from 'react';
import { EDGE_COLOR, EDGE_MARKED_COLOR, EDGE_SELECTED_COLOR } from './graph-to-flow';

// An edge with its condition as a small HTML label, wrapped to two lines, so long
// descriptions stay readable instead of running across the canvas.
export const LabelledEdge = memo(function LabelledEdge(props: EdgeProps) {
  const [path, labelX, labelY] = getBezierPath(props);
  const { label, selected, markerEnd, style, data } = props;
  // A mark from a refused Save wins over the selection, so the error stays visible.
  const marked = Boolean(data?.marked);
  const stroke = marked ? EDGE_MARKED_COLOR : selected ? EDGE_SELECTED_COLOR : EDGE_COLOR;
  return (
    <>
      <BaseEdge
        path={path}
        markerEnd={markerEnd}
        style={{
          ...style,
          stroke,
          strokeWidth: selected || marked ? 2.5 : 2,
        }}
      />
      {label && (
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
              border: marked ? 2 : 1,
              borderColor: marked ? 'error.main' : selected ? 'primary.main' : 'divider',
              borderRadius: 1,
              display: '-webkit-box',
              WebkitLineClamp: 2,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
            }}
          >
            {label}
          </Box>
        </EdgeLabelRenderer>
      )}
    </>
  );
});
