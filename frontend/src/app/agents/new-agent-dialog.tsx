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
import { useCreateAgentMutation, useStartBuildMutation } from './agents.client';

interface NewAgentDialogProps {
  open: boolean;
  onClose: () => void;
}

// The Copilot's first message for an agent built from guidelines.
export const buildRequest = (guidelines: string) =>
  `Build this agent from the clinic's guidelines, then propose.\n\n${guidelines}`;

// Creates an agent from a name, then opens its editor. With guidelines in the optional
// field, it also asks the Copilot to build the agent from them; the editor then opens
// with the Copilot open, following that round.
export function NewAgentDialog({ open, onClose }: NewAgentDialogProps) {
  const [name, setName] = useState('');
  const [guidelines, setGuidelines] = useState('');
  // The agent made by a submit whose build then failed: a retry only builds it again.
  const [created, setCreated] = useState<string | null>(null);
  const navigate = useNavigate();
  const createAgent = useCreateAgentMutation();
  const startBuild = useStartBuildMutation();
  const trimmed = name.trim();
  const brief = guidelines.trim();
  const pending = createAgent.isPending || startBuild.isPending;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!trimmed) return;
    const agentId = created ?? (await createAgent.mutateAsync({ body: { name: trimmed } })).id;
    setCreated(agentId);
    if (brief) {
      await startBuild.mutateAsync({
        path: { agent_id: agentId },
        body: { text: buildRequest(brief) },
      });
    }
    setName('');
    setGuidelines('');
    close();
    navigate({ to: '/agents/$agentId', params: { agentId } });
  };

  const close = () => {
    setCreated(null);
    onClose();
  };

  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
      <form onSubmit={(event) => void submit(event).catch(() => {})}>
        <DialogTitle>New agent</DialogTitle>
        <DialogContent>
          <TextField
            autoFocus
            fullWidth
            label="Name"
            placeholder="Dermatology intake"
            value={name}
            onChange={(event) => setName(event.target.value)}
            // The agent already exists under this name.
            disabled={created !== null}
            margin="dense"
          />
          <TextField
            fullWidth
            multiline
            minRows={4}
            maxRows={14}
            label="Guidelines (optional)"
            placeholder="Paste the clinic's guidelines, and the Copilot builds the agent from them."
            value={guidelines}
            onChange={(event) => setGuidelines(event.target.value)}
            margin="dense"
          />
          {createAgent.isError && (
            <Alert severity="error" sx={{ mt: 1 }}>
              The agent couldn't be created. Is the backend running?
            </Alert>
          )}
          {startBuild.isError && (
            <Alert severity="error" sx={{ mt: 1 }}>
              The agent was created, but the Copilot couldn't start building it.
            </Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={close}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={!trimmed || pending}>
            {brief ? 'Create and build' : 'Create'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
