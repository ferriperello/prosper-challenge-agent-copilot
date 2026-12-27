import { Alert, Button, Snackbar, Stack, Typography } from '@mui/material';
import { useState } from 'react';
import { type DraftSync, type SaveStatus, useSaveStatus } from './draft-sync';

const statusText: Record<SaveStatus, string> = {
  saved: 'All changes saved',
  saving: 'Saving…',
  unsaved: 'Unsaved changes',
  failed: "Couldn't save",
};

type Message = { severity: 'success' | 'error'; text: string };

// The editor's header actions: the autosave status and the Save button, which saves a
// new version or marks what's wrong. Warnings never block a save.
// `onSaved` runs after a version is saved, so the page can refresh the version list.
export function SaveBar({ sync, onSaved }: { sync: DraftSync; onSaved?: () => void }) {
  const status = useSaveStatus((s) => s.status);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);

  const save = async () => {
    setSaving(true);
    try {
      const result = await sync.save();
      setMessage(
        'issues' in result
          ? { severity: 'error', text: 'Fix the marked errors to save.' }
          : { severity: 'success', text: `Saved as version ${result.version}.` },
      );
      if (!('issues' in result)) onSaved?.();
    } catch {
      setMessage({ severity: 'error', text: "Couldn't reach the server. Try again." });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
      <Typography variant="body2" color={status === 'failed' ? 'error' : 'text.secondary'}>
        {statusText[status]}
      </Typography>
      <Button variant="contained" size="small" loading={saving} onClick={save}>
        Save version
      </Button>
      {message && (
        <Snackbar
          open
          autoHideDuration={4000}
          onClose={() => setMessage(null)}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
        >
          <Alert severity={message.severity} variant="filled" onClose={() => setMessage(null)}>
            {message.text}
          </Alert>
        </Snackbar>
      )}
    </Stack>
  );
}
