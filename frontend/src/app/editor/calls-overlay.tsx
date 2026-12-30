import {
  FormControlLabel,
  Paper,
  Stack,
  Switch,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material';
import { useFunnelQuery } from 'app/calls';
import type { Funnel } from 'client/types.gen';
import { useState } from 'react';
import { useEditorStore } from './editor.store';

export type VersionChoice = 'current' | 'previous';

// The two saved versions the overlay can count: the one callers reach now, and the one
// before it, when there is one.
const versionsToCount = (versions: number[]) => {
  const newest = [...versions].sort((a, b) => b - a);
  return { current: newest[0] ?? null, previous: newest[1] ?? null };
};

// The calls overlay's state: whether it's on, which version it counts, and that version's
// funnel. `traffic` is what the canvas draws: null while off, loading, or with no calls.
export function useCallTraffic(agentId: string, versions: number[]) {
  const showCalls = useEditorStore((s) => s.showCalls);
  const [choice, setChoice] = useState<VersionChoice>('current');
  const counted = versionsToCount(versions);
  // After a save leaves a single version, "previous" falls back to it.
  const version = choice === 'previous' ? (counted.previous ?? counted.current) : counted.current;
  const { data } = useFunnelQuery(agentId, version, showCalls);
  const traffic: Funnel | null = showCalls && data && data.calls > 0 ? data : null;
  return {
    showCalls,
    choice,
    setChoice,
    counted,
    version,
    funnel: showCalls ? data : undefined,
    traffic,
  };
}

type Props = ReturnType<typeof useCallTraffic>;

// The canvas's "Show calls" switch, with the version choice and a line on what it counts.
export function CallsOverlayControl({
  showCalls,
  choice,
  setChoice,
  counted,
  version,
  funnel,
}: Props) {
  const setShowCalls = useEditorStore((s) => s.setShowCalls);
  const caption =
    version === null
      ? 'No saved version yet'
      : !funnel
        ? null
        : funnel.calls === 0
          ? `No calls on v${version} yet`
          : `${funnel.calls} ${funnel.calls === 1 ? 'call' : 'calls'} on v${version}`;

  return (
    <Paper variant="outlined" sx={{ px: 1.5, py: 0.5 }}>
      <Stack spacing={0.5} sx={{ alignItems: 'flex-end' }}>
        <FormControlLabel
          control={
            <Switch
              size="small"
              checked={showCalls}
              onChange={(event) => setShowCalls(event.target.checked)}
            />
          }
          label="Show calls"
          labelPlacement="start"
          sx={{ m: 0 }}
        />
        {showCalls && counted.current !== null && (
          <ToggleButtonGroup
            size="small"
            exclusive
            value={counted.previous === null ? 'current' : choice}
            onChange={(_, next: VersionChoice | null) => next && setChoice(next)}
            aria-label="Version to count"
          >
            <ToggleButton value="current" sx={{ py: 0.25, textTransform: 'none' }}>
              v{counted.current} · current
            </ToggleButton>
            {counted.previous !== null && (
              <ToggleButton value="previous" sx={{ py: 0.25, textTransform: 'none' }}>
                v{counted.previous} · previous
              </ToggleButton>
            )}
          </ToggleButtonGroup>
        )}
        {showCalls && caption && (
          <Typography variant="caption" color="text.secondary">
            {caption}
          </Typography>
        )}
      </Stack>
    </Paper>
  );
}
