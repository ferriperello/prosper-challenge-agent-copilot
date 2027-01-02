import { Box, ButtonBase, Collapse, LinearProgress, Stack, Typography } from '@mui/material';
import { FunctionCallLine } from 'app/call';
import type { Turn } from 'client/types.gen';
import { useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import type { ChatStep, LiveRound, RunSummary, ScenarioProgress } from './copilot.types';
import { describeStep, stepFailed } from './step-label';

// Opens a scenario run's result for one scenario, in the editor's right column.
export type OpenRun = (runId: string, scenarioId: string) => void;

interface ChatProps {
  turns: Turn[];
  // The round going on, until the stored conversation has its turn.
  live: LiveRound | null;
  onOpenRun: OpenRun;
}

// How close to the bottom, in pixels, still counts as reading the newest line.
const NEAR_BOTTOM_PX = 48;

// The conversation: stored turns, then the live round while one runs. It keeps the
// newest line in view, unless you scrolled up to read.
export function Chat({ turns, live, onOpenRun }: ChatProps) {
  const scroller = useRef<HTMLDivElement>(null);
  const following = useRef(true);

  // `turns` and `live` change on every new turn, step and piece of text.
  // biome-ignore lint/correctness/useExhaustiveDependencies: scroll on each change.
  useEffect(() => {
    const element = scroller.current;
    if (element && following.current) element.scrollTop = element.scrollHeight;
  }, [turns, live]);

  const onScroll = () => {
    const element = scroller.current;
    if (!element) return;
    following.current =
      element.scrollHeight - element.scrollTop - element.clientHeight < NEAR_BOTTOM_PX;
  };

  return (
    <Box ref={scroller} onScroll={onScroll} sx={{ flex: 1, minHeight: 0, overflowY: 'auto', p: 2 }}>
      {turns.length === 0 && !live ? (
        <Typography variant="body2" color="text.secondary">
          Ask what's wrong with the calls, ask for a change, or paste guidelines to build the agent
          from them.
        </Typography>
      ) : (
        <Stack sx={{ gap: 2 }}>
          {turns.map((turn, index) =>
            turn.role === 'user' ? (
              // biome-ignore lint/suspicious/noArrayIndexKey: turns only grow at the end, and two can share a second.
              <UserLine key={index} text={turn.text} />
            ) : (
              <CopilotTurn
                // biome-ignore lint/suspicious/noArrayIndexKey: as above.
                key={index}
                steps={turn.steps ?? []}
                text={turn.text}
                onOpenRun={onOpenRun}
              />
            ),
          )}
          {live && (
            <CopilotTurn
              steps={live.steps}
              text={live.text}
              progress={live.progress}
              working={!live.ended}
              onOpenRun={onOpenRun}
            />
          )}
        </Stack>
      )}
    </Box>
  );
}

function UserLine({ text }: { text: string }) {
  return (
    <Box
      sx={{ alignSelf: 'flex-end', maxWidth: '90%', bgcolor: 'grey.100', borderRadius: 2, p: 1.5 }}
    >
      <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
        {text}
      </Typography>
    </Box>
  );
}

interface CopilotTurnProps {
  steps: ChatStep[];
  text: string;
  progress?: Record<string, ScenarioProgress>;
  // The round is still going.
  working?: boolean;
  onOpenRun: OpenRun;
}

// The Copilot's turn: the steps it took, then its reply.
function CopilotTurn({ steps, text, progress = {}, working = false, onOpenRun }: CopilotTurnProps) {
  return (
    <Box>
      <Typography variant="overline" color="text.secondary" sx={{ lineHeight: 1.5 }}>
        Copilot
      </Typography>
      {steps.length > 0 && (
        <Stack sx={{ gap: 0.25, mb: 1 }}>
          {steps.map((step) =>
            step.tool === 'run_scenarios' ? (
              <ScenarioRunStep
                key={step.call_id}
                step={step}
                progress={progress}
                onOpenRun={onOpenRun}
              />
            ) : (
              <StepLine key={step.call_id} step={step} />
            ),
          )}
        </Stack>
      )}
      {text && <CopilotText text={text} />}
      {working && !text && (
        <Typography variant="body2" color="text.secondary">
          Working…
        </Typography>
      )}
    </Box>
  );
}

// The Copilot's text, as markdown: it writes bold, lists and the developers note.
export function CopilotText({ text }: { text: string }) {
  return (
    <Box
      sx={{
        typography: 'body2',
        wordBreak: 'break-word',
        '& p': { my: 0.75 },
        '& ul, & ol': { my: 0.75, pl: 2.5 },
        '& code': { fontFamily: 'monospace', fontSize: '0.85em' },
      }}
    >
      <Markdown>{text}</Markdown>
    </Box>
  );
}

// One tool step as a short line in words; clicking it shows the raw arguments and result.
export function StepLine({ step }: { step: ChatStep }) {
  const [open, setOpen] = useState(false);
  const failed = stepFailed(step);
  return (
    <Box>
      <ButtonBase
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        sx={{ width: '100%', justifyContent: 'flex-start', borderRadius: 1, px: 0.5 }}
      >
        <Typography
          variant="caption"
          color={failed ? 'warning.main' : 'text.secondary'}
          sx={{ textAlign: 'left' }}
        >
          {describeStep(step)}
          {step.pending && ' …'}
          {failed && ' (failed)'}
        </Typography>
      </ButtonBase>
      <Collapse in={open} unmountOnExit>
        <Box sx={{ mt: 0.5, mb: 1 }}>
          <FunctionCallLine name={step.tool} args={step.arguments} result={step.result} />
        </Box>
      </Collapse>
    </Box>
  );
}

const isRunSummary = (result: unknown): result is RunSummary =>
  typeof result === 'object' && result !== null && 'run_id' in result && 'results' in result;

interface ScenarioRunStepProps {
  step: ChatStep;
  progress: Record<string, ScenarioProgress>;
  onOpenRun: OpenRun;
}

// A `run_scenarios` step: progress while it runs, then each scenario's score. Clicking
// a score opens the stored run in the right column, like a run from the Scenarios tab.
export function ScenarioRunStep({ step, progress, onOpenRun }: ScenarioRunStepProps) {
  if (step.pending) {
    const counts = Object.values(progress);
    const done = counts.reduce((sum, p) => sum + p.done, 0);
    const of = counts.reduce((sum, p) => sum + p.of, 0);
    return (
      <Box sx={{ px: 0.5, py: 0.5 }}>
        <Typography variant="caption" color="text.secondary">
          {describeStep(step)}… {of > 0 && `${done} of ${of} calls done`}
        </Typography>
        <LinearProgress
          variant={of > 0 ? 'determinate' : 'indeterminate'}
          value={of > 0 ? (100 * done) / of : undefined}
          sx={{ mt: 0.5 }}
        />
      </Box>
    );
  }
  if (!isRunSummary(step.result)) return <StepLine step={step} />;
  const { run_id: runId, results } = step.result;
  const passed = results.filter((r) => r.passed).length;
  return (
    <Box sx={{ px: 0.5, py: 0.5 }}>
      <Typography variant="caption" color="text.secondary">
        {describeStep(step)}: {passed} of {results.length} passed
      </Typography>
      <Stack sx={{ mt: 0.5, gap: 0.25 }}>
        {results.map((result) => (
          <ButtonBase
            key={result.id}
            onClick={() => onOpenRun(runId, result.id)}
            aria-label={`${result.name}: ${result.score}, open the run`}
            sx={{
              justifyContent: 'space-between',
              borderRadius: 1,
              px: 1,
              py: 0.25,
              bgcolor: 'grey.50',
            }}
          >
            <Typography variant="caption" sx={{ textAlign: 'left' }}>
              {result.name}
            </Typography>
            <Typography
              variant="caption"
              sx={{ fontWeight: 600, color: result.passed ? 'success.main' : 'error.main' }}
            >
              {result.score}
            </Typography>
          </ButtonBase>
        ))}
      </Stack>
    </Box>
  );
}
