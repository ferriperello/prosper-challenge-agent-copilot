import { Alert } from '@mui/material';
import { PipecatClient } from '@pipecat-ai/client-js';
import { PipecatClientAudio, PipecatClientProvider } from '@pipecat-ai/client-react';
import { SmallWebRTCTransport } from '@pipecat-ai/small-webrtc-transport';
import { type PropsWithChildren, useState } from 'react';

// The client throws when the browser has no WebRTC; the panel then says so instead of
// taking the editor down with it.
const createClient = (): PipecatClient | null => {
  try {
    return new PipecatClient({
      transport: new SmallWebRTCTransport(),
      enableMic: true,
      enableCam: false,
    });
  } catch {
    return null;
  }
};

// One Pipecat client while the call panel is open, over WebRTC to the backend's runner,
// with the microphone on and no camera. `PipecatClientAudio` plays the bot's voice.
export function CallProvider({ children }: PropsWithChildren) {
  const [client] = useState(createClient);
  if (!client) {
    return <Alert severity="warning">This browser can't place calls: it has no WebRTC.</Alert>;
  }
  return (
    <PipecatClientProvider client={client}>
      {children}
      <PipecatClientAudio />
    </PipecatClientProvider>
  );
}
