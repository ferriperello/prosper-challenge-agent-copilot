import CancelOutlined from '@mui/icons-material/CancelOutlined';
import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import { Alert, Box, IconButton, Stack, Tab, Tabs, Typography } from '@mui/material';
import { FunctionCallLine, SpeechLine } from 'app/call';
import type { CallRecord, RunResult, Verdict } from 'client/types.gen';
import { useState } from 'react';
import { useRunQuery } from './scenarios.client';
import { score } from './scenarios-panel';

type ScenarioResultPanelProps = {
  agentId: string;
  runId: string;
  scenarioId: string;
  onClose: () => void;
};

const outcomeIcon = {
  passed: <CheckCircleOutlined color="success" fontSize="small" />,
  failed: <CancelOutlined color="error" fontSize="small" />,
  error: <ErrorOutlineOutlined color="warning" fontSize="small" />,
} as const;

// One scenario's result from one run, in the right column: its score, a tab per call,
// and in each the expectations (failures first, with the reason and the quoted turn),
// then the call's transcript with each function call in its place.
export function ScenarioResultPanel({
  agentId,
  runId,
  scenarioId,
  onClose,
}: ScenarioResultPanelProps) {
  const { data: run, isError } = useRunQuery(agentId, runId);
  const [tab, setTab] = useState(0);
  const result = run?.results?.find((r) => r.scenario.id === scenarioId);

  return (
    <Stack sx={{ height: '100%', p: 2, gap: 1.5 }}>
      <Stack direction="row" sx={{ alignItems: 'flex-start', justifyContent: 'space-between' }}>
        <Box>
          <Typography variant="h2" sx={{ fontSize: '1rem', fontWeight: 600 }}>
            {result?.scenario.name ?? 'Scenario result'}
          </Typography>
          {result && (
            <Typography variant="body2" color={result.passed ? 'success.main' : 'error.main'}>
              {result.passed ? 'Passed' : 'Failed'}: {score(result.runs.map((r) => r.outcome))}{' '}
              calls passed
            </Typography>
          )}
          {run?.target === 'proposal' && (
            <Typography variant="caption" color="text.secondary">
              On the Copilot's proposal
            </Typography>
          )}
        </Box>
        <IconButton size="small" aria-label="Close" onClick={onClose}>
          <CloseOutlined fontSize="small" />
        </IconButton>
      </Stack>
      {isError && <Alert severity="error">This run couldn't be loaded.</Alert>}
      {result && (
        <>
          <Tabs value={tab} onChange={(_, next: number) => setTab(next)} variant="fullWidth">
            {result.runs.map((call, index) => (
              <Tab
                // Calls have no id; their position in the run is what names them.
                // biome-ignore lint/suspicious/noArrayIndexKey: the list never reorders.
                key={index}
                label={`Call ${index + 1}`}
                icon={outcomeIcon[call.outcome]}
                iconPosition="start"
                sx={{ minHeight: 40 }}
              />
            ))}
          </Tabs>
          <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
            {result.runs[tab] && <CallResult call={result.runs[tab]} />}
          </Box>
        </>
      )}
    </Stack>
  );
}

function CallResult({ call }: { call: RunResult }) {
  // Failures first: they're what you opened the result for.
  const verdicts = [...(call.verdicts ?? [])].sort((a, b) => Number(a.passed) - Number(b.passed));
  return (
    <Stack sx={{ gap: 2 }}>
      {call.outcome === 'error' && (
        <Alert severity="warning">
          This call couldn't run, so it says nothing about the agent: {call.error}
        </Alert>
      )}
      {verdicts.length > 0 && (
        <Stack sx={{ gap: 1.5 }}>
          {verdicts.map((verdict) => (
            <VerdictLine key={verdict.expectation.description} verdict={verdict} />
          ))}
        </Stack>
      )}
      {call.record && <Transcript record={call.record} />}
    </Stack>
  );
}

function VerdictLine({ verdict }: { verdict: Verdict }) {
  return (
    <Stack direction="row" sx={{ gap: 1 }}>
      <Box sx={{ pt: 0.25 }}>{outcomeIcon[verdict.passed ? 'passed' : 'failed']}</Box>
      <Box>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          {verdict.expectation.description}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {verdict.reason}
        </Typography>
        {verdict.quote && (
          <Typography
            variant="caption"
            component="blockquote"
            sx={{
              m: 0,
              mt: 0.5,
              pl: 1,
              borderLeft: 2,
              borderColor: 'divider',
              fontStyle: 'italic',
            }}
          >
            {verdict.quote}
          </Typography>
        )}
      </Box>
    </Stack>
  );
}

const endedBy = { agent: 'the agent', caller: 'the caller', turn_limit: 'the turn limit' };

function Transcript({ record }: { record: CallRecord }) {
  return (
    <Stack sx={{ gap: 1.5 }}>
      <Typography variant="caption" color="text.secondary">
        {record.nodes.join(' → ')}
        {/* Older records don't say how the call ended. */}
        {record.ended_by && ` · ended by ${endedBy[record.ended_by]}`}
      </Typography>
      {record.transcript.map((turn, index) =>
        turn.role === 'function_call' ? (
          <FunctionCallLine
            // biome-ignore lint/suspicious/noArrayIndexKey: a transcript never reorders.
            key={index}
            name={turn.function}
            args={turn.args}
            result={turn.result}
          />
        ) : (
          // biome-ignore lint/suspicious/noArrayIndexKey: a transcript never reorders.
          <SpeechLine key={index} speaker={turn.role === 'user' ? 'Caller' : 'Agent'}>
            {turn.text}
          </SpeechLine>
        ),
      )}
    </Stack>
  );
}
