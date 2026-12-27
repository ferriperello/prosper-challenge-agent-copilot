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
          {messages.map((message) => (
            <Line key={`${message.role}-${message.createdAt}`} message={message} />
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
          {call.function_name ?? 'function'}
          {call.status !== 'completed' && ' …'}
        </Typography>
        {call.args && Object.keys(call.args).length > 0 && (
          <Typography variant="caption" component="div" sx={{ fontFamily: 'monospace' }}>
            {json(call.args)}
          </Typography>
        )}
        {call.result !== undefined && (
          <Typography
            variant="caption"
            component="div"
            color="text.secondary"
            sx={{ fontFamily: 'monospace' }}
          >
            → {json(call.result)}
          </Typography>
        )}
      </Box>
    );
  }
  if (message.role !== 'user' && message.role !== 'assistant') return null;
  return (
    <Box>
      <Typography variant="overline" color="text.secondary" sx={{ lineHeight: 1.5 }}>
        {message.role === 'user' ? 'You' : 'Agent'}
      </Typography>
      <Typography variant="body2">
        {message.parts.map((part) => (
          <span key={part.createdAt}>{partText(part)} </span>
        ))}
      </Typography>
    </Box>
  );
}
