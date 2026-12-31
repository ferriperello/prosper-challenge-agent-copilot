import AddCommentOutlined from '@mui/icons-material/AddCommentOutlined';
import AutoAwesomeOutlined from '@mui/icons-material/AutoAwesomeOutlined';
import ChevronLeft from '@mui/icons-material/ChevronLeft';
import Send from '@mui/icons-material/Send';
import {
  Alert,
  Box,
  CircularProgress,
  Fab,
  IconButton,
  Stack,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import type { DraftSync } from 'app/editor';
import { type KeyboardEvent, useState } from 'react';
import { Chat, type OpenRun } from './chat';
import {
  useConversationQuery,
  useNewConversationMutation,
  useSendMessageMutation,
} from './copilot.client';
import type { LiveRound } from './copilot.types';

// Whether the dock is open. When an agent's conversation first loads, it opens if the
// conversation has turns or a round runs, and stays collapsed for a fresh one; after
// that it changes only when you open or collapse it, so New conversation keeps it open.
export function useDockOpen(agentId: string) {
  const { data } = useConversationQuery(agentId);
  const [state, setState] = useState<{ agentId: string; open: boolean } | null>(null);
  // Set while rendering, React's way to derive state from a change: here, a new agent's
  // first loaded conversation.
  if (data && state?.agentId !== agentId) {
    setState({ agentId, open: data.turns.length > 0 || data.status === 'running' });
  }
  const open = state?.agentId === agentId && state.open;
  return [open, (next: boolean) => setState({ agentId, open: next })] as const;
}

interface CopilotDockProps {
  agentId: string;
  sync: DraftSync;
  // The round going on, from `useLiveRound`, which the editor page holds so it keeps
  // following while the dock is collapsed.
  live: LiveRound | null;
  onClose: () => void;
  onOpenRun: OpenRun;
}

// The Copilot's column on the left of the editor, full height: the conversation, the
// round going on, and the message box.
export function CopilotDock({ agentId, sync, live, onClose, onOpenRun }: CopilotDockProps) {
  const { data: conversation, isError } = useConversationQuery(agentId);
  const send = useSendMessageMutation(agentId, sync);
  const startNew = useNewConversationMutation(agentId);
  const [text, setText] = useState('');
  const running = conversation?.status === 'running' || send.isPending;
  const trimmed = text.trim();

  const submit = () => {
    if (!trimmed || running) return;
    send.mutate(trimmed, { onSuccess: () => setText('') });
  };

  const onKeyDown = (event: KeyboardEvent) => {
    // Enter sends; Shift+Enter starts a new line.
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <Box
      component="aside"
      aria-label="Copilot"
      sx={{
        width: 360,
        flexShrink: 0,
        display: 'flex',
        flexDirection: 'column',
        borderRight: 1,
        borderColor: 'divider',
        bgcolor: 'background.paper',
      }}
    >
      <Stack
        direction="row"
        sx={{ alignItems: 'center', px: 2, py: 1, borderBottom: 1, borderColor: 'divider' }}
      >
        <Typography variant="subtitle2" sx={{ flex: 1 }}>
          Copilot
        </Typography>
        <Tooltip title="New conversation">
          <span>
            <IconButton
              size="small"
              aria-label="New conversation"
              disabled={running || startNew.isPending}
              onClick={() => startNew.mutate({ path: { agent_id: agentId } })}
            >
              <AddCommentOutlined fontSize="small" />
            </IconButton>
          </span>
        </Tooltip>
        <Tooltip title="Collapse">
          <IconButton size="small" aria-label="Collapse the Copilot" onClick={onClose}>
            <ChevronLeft fontSize="small" />
          </IconButton>
        </Tooltip>
      </Stack>
      {isError ? (
        <Alert severity="error" sx={{ m: 2 }}>
          The conversation couldn't be loaded. Is the backend running?
        </Alert>
      ) : (
        <Chat turns={conversation?.turns ?? []} live={live} onOpenRun={onOpenRun} />
      )}
      <Box sx={{ p: 1.5, borderTop: 1, borderColor: 'divider' }}>
        {send.isError && (
          <Alert severity="error" sx={{ mb: 1 }}>
            The message couldn't be sent.
          </Alert>
        )}
        <Stack direction="row" sx={{ gap: 1, alignItems: 'flex-end' }}>
          <TextField
            fullWidth
            multiline
            maxRows={8}
            size="small"
            placeholder={running ? 'The Copilot is working…' : 'Message the Copilot'}
            slotProps={{ htmlInput: { 'aria-label': 'Message' } }}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={onKeyDown}
            disabled={running}
          />
          <IconButton
            color="primary"
            aria-label="Send"
            disabled={!trimmed || running}
            onClick={submit}
          >
            <Send fontSize="small" />
          </IconButton>
        </Stack>
      </Box>
    </Box>
  );
}

interface CopilotButtonProps {
  agentId: string;
  onOpen: () => void;
}

// The collapsed dock: a floating button over the canvas, showing when a round runs.
export function CopilotButton({ agentId, onOpen }: CopilotButtonProps) {
  const { data } = useConversationQuery(agentId);
  const running = data?.status === 'running';
  return (
    <Fab
      variant="extended"
      size="medium"
      color="primary"
      aria-label="Open the Copilot"
      onClick={onOpen}
      sx={{ position: 'absolute', left: 56, bottom: 16, zIndex: 5 }}
    >
      {running ? (
        <CircularProgress size={18} color="inherit" sx={{ mr: 1 }} />
      ) : (
        <AutoAwesomeOutlined sx={{ mr: 1 }} />
      )}
      Copilot
    </Fab>
  );
}
