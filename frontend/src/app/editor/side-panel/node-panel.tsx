import DeleteOutline from '@mui/icons-material/DeleteOutlined';
import {
  Autocomplete,
  Button,
  FormControlLabel,
  IconButton,
  MenuItem,
  Stack,
  Switch,
  TextField,
  Typography,
} from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { listToolsOptions } from 'client/@tanstack/react-query.gen';
import { useEditorStore } from '../editor.store';
import { type NodeId, nodesOf } from '../editor.types';
import { CommitField } from './commit-field';

const ROLES = ['developer', 'system', 'user', 'assistant'];

type TaskMessage = { role: string; content: string };

// Name, the task messages, `end`, and the tools, picked from GET /tools.
// The prompt is the list of task messages: each with a role and its content, plus add and remove.
export function NodePanel({ id }: { id: NodeId }) {
  // Selects this node's own object: the panel re-renders only when this node changes.
  const node = useEditorStore((s) => nodesOf(s.graph)[s.nodeIds.indexOf(id)]);
  const isStart = useEditorStore((s) => !!node?.name && s.graph.initial_node === node.name);
  const actions = useEditorStore.getState();
  const { data: catalog = [] } = useQuery(listToolsOptions());
  if (!node) return null;

  const messages = (node.task_messages ?? []) as TaskMessage[];
  const setMessages = (task_messages: TaskMessage[]) => actions.updateNode(id, { task_messages });
  const editMessage = (index: number, fields: Partial<TaskMessage>) =>
    setMessages(messages.map((m, i) => (i === index ? { ...m, ...fields } : m)));

  return (
    <Stack spacing={2}>
      <Typography variant="h2">Node</Typography>
      <CommitField
        required
        label="Name"
        helperText="Edges point at a node by this name. Saved on Enter or when you leave the field."
        value={node.name ?? ''}
        onCommit={(name) =>
          actions.renameNode(id, name) ? undefined : 'Another node already has this name.'
        }
      />
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <Button
          size="small"
          variant="outlined"
          disabled={isStart}
          onClick={() => actions.setInitialNode(id)}
        >
          {isStart ? 'Calls start here' : 'Start calls here'}
        </Button>
        <FormControlLabel
          control={
            <Switch checked={!!node.end} onChange={(e) => actions.setEnd(id, e.target.checked)} />
          }
          label="Ends the call"
        />
      </Stack>

      <Typography variant="subtitle2">Task messages</Typography>
      {messages.map((message, index) => (
        <Stack
          // Messages have no id of their own; their position is their identity here.
          // biome-ignore lint/suspicious/noArrayIndexKey: messages are edited in place, never reordered.
          key={index}
          spacing={1}
          sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: 1 }}
        >
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <TextField
              select
              size="small"
              label="Role"
              value={message.role}
              onChange={(e) => editMessage(index, { role: e.target.value })}
              sx={{ minWidth: 140 }}
            >
              {ROLES.map((role) => (
                <MenuItem key={role} value={role}>
                  {role}
                </MenuItem>
              ))}
            </TextField>
            <IconButton
              aria-label="Remove message"
              size="small"
              onClick={() => setMessages(messages.filter((_, i) => i !== index))}
            >
              <DeleteOutline fontSize="small" />
            </IconButton>
          </Stack>
          <TextField
            label="Content"
            multiline
            minRows={3}
            value={message.content ?? ''}
            onChange={(e) => editMessage(index, { content: e.target.value })}
          />
        </Stack>
      ))}
      <Button
        size="small"
        onClick={() => setMessages([...messages, { role: 'developer', content: '' }])}
        sx={{ alignSelf: 'flex-start' }}
      >
        Add message
      </Button>

      <Autocomplete
        multiple
        options={catalog.map((tool) => tool.name)}
        value={node.tools ?? []}
        onChange={(_, tools) => actions.updateNode(id, { tools: tools.length ? tools : undefined })}
        renderInput={(params) => (
          <TextField
            {...params}
            label="Tools"
            helperText="Functions the LLM can call without leaving the node."
          />
        )}
      />

      <Button color="error" variant="outlined" onClick={() => actions.deleteNode(id)}>
        Delete node
      </Button>
    </Stack>
  );
}
