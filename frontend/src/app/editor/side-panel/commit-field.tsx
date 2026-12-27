import { TextField, type TextFieldProps } from '@mui/material';
import { useEffect, useState } from 'react';

type CommitFieldProps = Omit<TextFieldProps, 'value' | 'onChange' | 'onBlur'> & {
  value: string;
  onCommit: (value: string) => void;
};

// A text field that writes on blur or Enter instead of on every keystroke. For names that
// other parts of the graph refer to, where a half-typed value would be a real rename.
export function CommitField({ value, onCommit, ...props }: CommitFieldProps) {
  const [draft, setDraft] = useState(value);
  // Follow the store when the value changes from elsewhere, such as another selection.
  useEffect(() => setDraft(value), [value]);

  const commit = () => {
    if (draft !== value) onCommit(draft);
  };

  return (
    <TextField
      {...props}
      value={draft}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === 'Enter') commit();
        if (event.key === 'Escape') setDraft(value);
      }}
    />
  );
}
