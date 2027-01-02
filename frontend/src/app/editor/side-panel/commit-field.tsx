import { TextField, type TextFieldProps } from '@mui/material';
import { useEffect, useState } from 'react';

type CommitFieldProps = Omit<TextFieldProps, 'value' | 'onChange' | 'onBlur'> & {
  value: string;
  // Returns why the value was refused, if it was; the field then shows it and goes back.
  onCommit: (value: string) => string | undefined;
};

// A text field that writes on blur or Enter instead of on every keystroke. For names that
// other parts of the graph refer to, where a half-typed value would be a real rename.
export function CommitField({ value, onCommit, helperText, error, ...props }: CommitFieldProps) {
  const [draft, setDraft] = useState(value);
  const [refused, setRefused] = useState<string | null>(null);
  // Follow the store when the value changes from elsewhere, such as another selection.
  useEffect(() => setDraft(value), [value]);

  const commit = () => {
    if (draft === value) return;
    const reason = onCommit(draft);
    setRefused(reason ?? null);
    if (reason) setDraft(value);
  };

  return (
    <TextField
      {...props}
      error={error || refused !== null}
      helperText={refused ?? helperText}
      value={draft}
      onChange={(event) => {
        setDraft(event.target.value);
        setRefused(null);
      }}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === 'Enter') commit();
        if (event.key === 'Escape') setDraft(value);
      }}
    />
  );
}
