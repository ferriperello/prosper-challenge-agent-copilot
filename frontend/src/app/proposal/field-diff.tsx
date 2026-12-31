import { Box, Typography } from '@mui/material';
import type { FieldChange } from 'client/types.gen';
import { diffWords } from 'diff';

// A field's value as text: a task message list reads as its messages' content.
export const asText = (value: unknown): string => {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value;
  if (
    Array.isArray(value) &&
    value.every((item) => typeof item === 'object' && item !== null && 'content' in item)
  ) {
    return value.map((item) => String(item.content)).join('\n\n');
  }
  return JSON.stringify(value);
};

// "task_messages" reads as "Task messages".
export const fieldLabel = (field: string) => {
  const words = field.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
};

// A value long enough to diff word by word, rather than show as "before → after".
const isLong = (text: string) => text.length > 40 || text.includes('\n');

const removedStyle = { bgcolor: 'rgba(220, 38, 38, 0.15)', color: 'error.dark' } as const;
const addedStyle = {
  bgcolor: 'rgba(22, 163, 74, 0.18)',
  color: 'success.dark',
  textDecoration: 'none',
} as const;

// One changed field in the side panel. A text field shows one block, words removed struck
// through and words added marked, from `diff`'s word diff; a short value shows
// "before → after".
export function FieldDiff({ change }: { change: FieldChange }) {
  const before = asText(change.before);
  const after = asText(change.after);
  return (
    <Box sx={{ mb: 1.5 }}>
      <Typography variant="overline" color="text.secondary" sx={{ lineHeight: 1.5 }}>
        {fieldLabel(change.field)}
      </Typography>
      {isLong(before) || isLong(after) ? (
        <Typography variant="body2" component="div" sx={{ whiteSpace: 'pre-wrap' }}>
          {diffWords(before, after).map((part, i) =>
            part.removed ? (
              // biome-ignore lint/suspicious/noArrayIndexKey: the parts never reorder.
              <Box key={i} component="del" sx={removedStyle}>
                {part.value}
              </Box>
            ) : part.added ? (
              // biome-ignore lint/suspicious/noArrayIndexKey: the parts never reorder.
              <Box key={i} component="ins" sx={addedStyle}>
                {part.value}
              </Box>
            ) : (
              // biome-ignore lint/suspicious/noArrayIndexKey: the parts never reorder.
              <span key={i}>{part.value}</span>
            ),
          )}
        </Typography>
      ) : (
        <Typography variant="body2">
          <Box component="del" sx={removedStyle}>
            {before || '(none)'}
          </Box>
          {' → '}
          <Box component="ins" sx={addedStyle}>
            {after || '(none)'}
          </Box>
        </Typography>
      )}
    </Box>
  );
}
