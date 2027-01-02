import { Box, Stack, Typography } from '@mui/material';
import {
  type ConversationMessage,
  type ConversationMessagePart,
  usePipecatConversation,
} from '@pipecat-ai/client-react';
import { type ReactNode, useEffect, useRef } from 'react';

// A part's text: the user's is plain; the bot's is split into what was already spoken
// and what is still to come, shown together.
const partText = (part: ConversationMessagePart): ReactNode => {
  const { text } = part;
  if (typeof text === 'object' && text !== null && 'spoken' in text) {
    return `${text.spoken}${text.unspoken}`;
  }
  return text;
};

const json = (value: unknown) => (typeof value === 'string' ? value : JSON.stringify(value));

// The call so far: the caller's and the agent's turns, and each function the agent
// called, a tool or a move to another node, with its arguments and result. It fills the
// space it's given and keeps the newest line in view.
export function Transcript() {
  const { messages } = usePipecatConversation();
  const scroller = useRef<HTMLDivElement>(null);

  // `messages` changes on every new line and as the agent's text streams in.
  useEffect(() => {
    const element = scroller.current;
    if (element && messages.length > 0) element.scrollTop = element.scrollHeight;
  }, [messages]);

  return (
    <Box ref={scroller} sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
      {messages.length === 0 ? (
        <Typography variant="body2" color="text.secondary">
          The transcript appears here during the call.
        </Typography>
      ) : (
        <Stack sx={{ gap: 1.5 }}>
          {messages.map((message, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: the transcript only grows at the end, and two lines can share a time.
            <Line key={index} message={message} />
          ))}
        </Stack>
      )}
    </Box>
  );
}

function Line({ message }: { message: ConversationMessage }) {
  const call = message.functionCall;
  if (message.role === 'function_call' && call) {
    return (
      <FunctionCallLine
        name={call.function_name ?? 'function'}
        args={call.args}
        result={call.result}
        pending={call.status !== 'completed'}
      />
    );
  }
  if (message.role !== 'user' && message.role !== 'assistant') return null;
  return (
    <SpeechLine speaker={message.role === 'user' ? 'You' : 'Agent'}>
      {message.parts.map((part, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: as above, for the parts of one line.
        <span key={index}>{partText(part)} </span>
      ))}
    </SpeechLine>
  );
}

// One turn of speech: who spoke, then what they said.
export function SpeechLine({ speaker, children }: { speaker: string; children: ReactNode }) {
  return (
    <Box>
      <Typography variant="overline" color="text.secondary" sx={{ lineHeight: 1.5 }}>
        {speaker}
      </Typography>
      <Typography variant="body2">{children}</Typography>
    </Box>
  );
}

type FunctionCallLineProps = {
  name: string;
  args?: Record<string, unknown> | null;
  result?: unknown;
  // Still waiting for its result.
  pending?: boolean;
};

// A function the agent called, a tool or a move to another node: its name, its
// arguments, and its result once it has one.
export function FunctionCallLine({ name, args, result, pending = false }: FunctionCallLineProps) {
  return (
    <Box
      sx={{
        border: 1,
        borderColor: 'divider',
        borderRadius: 1,
        px: 1.5,
        py: 1,
        bgcolor: 'grey.50',
      }}
    >
      <Typography variant="caption" sx={{ fontFamily: 'monospace', fontWeight: 600 }}>
        {name}
        {pending && ' …'}
      </Typography>
      {args && Object.keys(args).length > 0 && (
        <Typography variant="caption" component="div" sx={{ fontFamily: 'monospace' }}>
          {json(args)}
        </Typography>
      )}
      {result !== undefined && result !== null && (
        <Typography
          variant="caption"
          component="div"
          color="text.secondary"
          sx={{ fontFamily: 'monospace' }}
        >
          → {json(result)}
        </Typography>
      )}
    </Box>
  );
}
