import CallEndOutlined from '@mui/icons-material/CallEndOutlined';
import CallOutlined from '@mui/icons-material/CallOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import MicOffOutlined from '@mui/icons-material/MicOffOutlined';
import MicOutlined from '@mui/icons-material/MicOutlined';
import {
  Button,
  IconButton,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import { usePipecatClientMicControl } from '@pipecat-ai/client-react';
import type { DraftSync } from 'app/editor';
import { useEffect, useState } from 'react';
import type { CallState, CallTarget } from './call.types';
import { CallProvider } from './call-provider';
import { MessageInput } from './message-input';
import { Transcript } from './transcript';
import { useTestCall } from './use-test-call';

// The chosen target is filled with the primary colour; one you can pick is outlined
// in it; one you can't pick yet is grey and dashed.
const targetStyles = {
  '& .MuiToggleButton-root': {
    color: 'primary.main',
    borderColor: 'primary.main',
    '&.Mui-selected, &.Mui-selected:hover': {
      bgcolor: 'primary.main',
      color: 'primary.contrastText',
    },
    '&.Mui-disabled': { color: 'text.disabled', borderColor: 'divider', borderStyle: 'dashed' },
    // During a call both are disabled; the one running stays filled, a little faded.
    '&.Mui-selected.Mui-disabled': {
      bgcolor: 'primary.main',
      color: 'primary.contrastText',
      borderStyle: 'solid',
      opacity: 0.6,
    },
  },
} as const;

const statusText = (state: CallState, error: string | null): string =>
  ({
    idle: 'Talk to the agent through your microphone, or type below.',
    checking: 'Checking the draft…',
    refused: 'Fix the marked errors to call.',
    connecting: 'Connecting…',
    live: 'Live',
    failed: error ? `The call failed: ${error}` : 'The call failed.',
  })[state];

// The test call panel: draft or latest version, start and hang up, the mic, the call's
// state, and the live transcript, with tool calls and their results.
// It replaces the side panel while open, and the page makes the canvas read-only while
// `onRunningChange` says a call runs, so what you see is what runs. The Pipecat client
// exists only while the panel is open; closing it ends the call.
type CallPanelProps = {
  agentId: string;
  sync: DraftSync;
  hasVersions: boolean;
  onClose: () => void;
  onRunningChange: (running: boolean) => void;
};

export function CallPanel(props: CallPanelProps) {
  return (
    <CallProvider>
      <CallPanelBody {...props} />
    </CallProvider>
  );
}

function CallPanelBody({ agentId, sync, hasVersions, onClose, onRunningChange }: CallPanelProps) {
  const [target, setTarget] = useState<CallTarget>('draft');
  const { enableMic, isMicEnabled } = usePipecatClientMicControl();
  const { state, error, start, stop } = useTestCall(agentId, sync);
  const busy = state === 'checking' || state === 'connecting' || state === 'live';

  useEffect(() => {
    onRunningChange(busy);
  }, [busy, onRunningChange]);
  useEffect(() => () => onRunningChange(false), [onRunningChange]);

  return (
    <Stack sx={{ height: '100%', p: 2, gap: 2 }}>
      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
        <Typography variant="h2">Test call</Typography>
        <IconButton aria-label="Close the test call" onClick={onClose}>
          <CloseOutlined />
        </IconButton>
      </Stack>

      <ToggleButtonGroup
        exclusive
        size="small"
        fullWidth
        value={target}
        disabled={busy}
        onChange={(_, value: CallTarget | null) => value && setTarget(value)}
        aria-label="What the call runs"
        sx={targetStyles}
      >
        <ToggleButton value="draft">Draft</ToggleButton>
        {/* A span keeps the tooltip working on a disabled button. The group can't
            reach a button inside it, so this one gets its state and click itself. */}
        <Tooltip title={hasVersions ? '' : 'Save a version first'}>
          <span style={{ flex: 1, display: 'flex' }}>
            <ToggleButton
              value="latest"
              selected={target === 'latest'}
              onChange={() => setTarget('latest')}
              disabled={!hasVersions || busy}
              sx={{ flex: 1 }}
            >
              Latest version
            </ToggleButton>
          </span>
        </Tooltip>
      </ToggleButtonGroup>

      <Stack direction="row" sx={{ gap: 1, alignItems: 'center' }}>
        {busy ? (
          <Button
            variant="contained"
            color="error"
            startIcon={<CallEndOutlined />}
            onClick={stop}
            disabled={state === 'checking'}
          >
            Hang up
          </Button>
        ) : (
          <Button variant="contained" startIcon={<CallOutlined />} onClick={() => start(target)}>
            Start call
          </Button>
        )}
        {state === 'live' && (
          <IconButton
            aria-label={isMicEnabled ? 'Mute the microphone' : 'Unmute the microphone'}
            onClick={() => enableMic(!isMicEnabled)}
          >
            {isMicEnabled ? <MicOutlined /> : <MicOffOutlined color="error" />}
          </IconButton>
        )}
      </Stack>

      <Typography
        variant="body2"
        role="status"
        color={state === 'refused' || state === 'failed' ? 'error' : 'text.secondary'}
      >
        {statusText(state, error)}
      </Typography>

      <Transcript />
      <MessageInput disabled={state !== 'live'} />
    </Stack>
  );
}
