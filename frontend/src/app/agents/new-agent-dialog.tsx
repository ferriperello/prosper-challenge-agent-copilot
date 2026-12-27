import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  TextField,
} from '@mui/material';
import { useNavigate } from '@tanstack/react-router';
import { type FormEvent, useState } from 'react';
import { useCreateAgentMutation } from './agents.client';

interface NewAgentDialogProps {
  open: boolean;
  onClose: () => void;
}

// Creates an agent from a name, then opens its editor.
export function NewAgentDialog({ open, onClose }: NewAgentDialogProps) {
  const [name, setName] = useState('');
  const navigate = useNavigate();
  const createAgent = useCreateAgentMutation();
  const trimmed = name.trim();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!trimmed) return;
    createAgent.mutate(
      { body: { name: trimmed } },
      {
        onSuccess: (agent) => {
          setName('');
          onClose();
          navigate({ to: '/agents/$agentId', params: { agentId: agent.id } });
        },
      },
    );
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="xs">
      <form onSubmit={submit}>
        <DialogTitle>New agent</DialogTitle>
        <DialogContent>
          <TextField
            autoFocus
            fullWidth
            label="Name"
            placeholder="Dermatology intake"
            value={name}
            onChange={(event) => setName(event.target.value)}
            margin="dense"
          />
          {createAgent.isError && (
            <Alert severity="error" sx={{ mt: 1 }}>
              The agent couldn't be created. Is the backend running?
            </Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={!trimmed || createAgent.isPending}>
            Create
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
