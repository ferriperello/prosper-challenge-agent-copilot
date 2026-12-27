import { Stack, TextField, Typography } from '@mui/material';
import { useShallow } from 'zustand/react/shallow';
import { useEditorStore } from '../editor.store';

// With nothing selected: the agent's name, persona, voice and model.
export function AgentPanel() {
  const { name, persona, voice_id, model } = useEditorStore(
    useShallow((s) => ({
      name: s.graph.name,
      persona: s.graph.persona,
      voice_id: s.graph.voice_id,
      model: s.graph.model,
    })),
  );
  const updateAgent = useEditorStore((s) => s.updateAgent);

  return (
    <Stack spacing={2}>
      <Typography variant="h2">Agent</Typography>
      <TextField
        required
        label="Name"
        value={name ?? ''}
        onChange={(e) => updateAgent({ name: e.target.value })}
      />
      <TextField
        label="Persona"
        helperText="Sent with every node, unless the node has its own role message."
        multiline
        minRows={4}
        value={persona ?? ''}
        // An empty optional field is removed, not stored as "".
        onChange={(e) => updateAgent({ persona: e.target.value || undefined })}
      />
      <TextField
        label="Voice id"
        placeholder="21m00Tcm4TlvDq8ikWAM"
        value={voice_id ?? ''}
        onChange={(e) => updateAgent({ voice_id: e.target.value || undefined })}
      />
      <TextField
        label="Model"
        placeholder="gpt-4o"
        value={model ?? ''}
        onChange={(e) => updateAgent({ model: e.target.value || undefined })}
      />
    </Stack>
  );
}
