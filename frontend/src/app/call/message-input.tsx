import SendOutlined from '@mui/icons-material/SendOutlined';
import { IconButton, Stack, TextField } from '@mui/material';
import { usePipecatConversation } from '@pipecat-ai/client-react';
import { type FormEvent, useState } from 'react';

// Types a turn for the caller, for testing without a microphone. The bot adds it to the
// conversation as the caller's words and answers it out loud at once.
export function MessageInput({ disabled }: { disabled: boolean }) {
  const { sendText } = usePipecatConversation();
  const [text, setText] = useState('');

  const send = (event: FormEvent) => {
    event.preventDefault();
    const message = text.trim();
    if (!message) return;
    void sendText(message);
    setText('');
  };

  return (
    <Stack component="form" direction="row" onSubmit={send} sx={{ gap: 1, alignItems: 'center' }}>
      <TextField
        size="small"
        fullWidth
        placeholder={disabled ? 'Start a call to type to the agent' : 'Type to the agent'}
        slotProps={{ htmlInput: { 'aria-label': 'Message to the agent' } }}
        value={text}
        disabled={disabled}
        onChange={(event) => setText(event.target.value)}
      />
      <IconButton type="submit" aria-label="Send" disabled={disabled || !text.trim()}>
        <SendOutlined />
      </IconButton>
    </Stack>
  );
}
