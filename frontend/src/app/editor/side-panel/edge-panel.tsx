import DeleteOutline from '@mui/icons-material/DeleteOutlined';
import {
  Button,
  Checkbox,
  FormControlLabel,
  IconButton,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { uniqueName, useEditorStore } from '../editor.store';
import { edgesOf, functionOf, type NodeId, nodesOf } from '../editor.types';
import { CommitField } from './commit-field';
import {
  addField,
  type FieldSchema,
  removeField,
  renameField,
  setRequired,
  updateField,
} from './edge-fields';

const TYPES = ['string', 'number', 'integer', 'boolean'];

// Function name, description (the condition), target, and the fields the LLM collects:
// name, type, description, allowed values, required.
export function EdgePanel({ source, function: fn }: { source: NodeId; function: string }) {
  const edge = useEditorStore((s) =>
    edgesOf(nodesOf(s.graph)[s.nodeIds.indexOf(source)] ?? {}).find((e) => functionOf(e) === fn),
  );
  // A joined string, so the selector returns an equal value until a name really changes.
  const names = useEditorStore((s) =>
    [...new Set(nodesOf(s.graph).map((n) => n.name ?? ''))].join('\n'),
  );
  const actions = useEditorStore.getState();
  if (!edge) return null;

  const update = (fields: Parameters<typeof actions.updateEdge>[2]) =>
    actions.updateEdge(source, fn, fields);
  const properties = (edge.properties ?? {}) as Record<string, FieldSchema>;
  const required = new Set(edge.required ?? []);

  return (
    <Stack spacing={2}>
      <Typography variant="h2">Edge</Typography>
      <CommitField
        required
        label="Function"
        helperText="The tool name the LLM calls to take this edge. Saved on Enter or when you leave the field."
        value={edge.function ?? ''}
        onCommit={(value) =>
          update({ function: value })
            ? undefined
            : 'Another edge of this node already has this function.'
        }
      />
      <TextField
        required
        label="Condition"
        helperText="When the LLM should take this edge. Shown on the canvas."
        multiline
        minRows={2}
        value={edge.description ?? ''}
        onChange={(e) => update({ description: e.target.value })}
      />
      <TextField
        select
        required
        label="Goes to"
        value={edge.target ?? ''}
        onChange={(e) => update({ target: e.target.value })}
      >
        {names.split('\n').map((name) => (
          <MenuItem key={name} value={name}>
            {name || 'Unnamed node'}
          </MenuItem>
        ))}
      </TextField>

      <Typography variant="subtitle2">Collected fields</Typography>
      {Object.entries(properties).map(([name, schema]) => (
        <Stack
          key={name}
          spacing={1}
          sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: 1 }}
        >
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <CommitField
              size="small"
              label="Name"
              value={name}
              onCommit={(to) => {
                update(renameField(edge, name, to));
                return undefined;
              }}
            />
            <TextField
              select
              size="small"
              label="Type"
              value={schema.type ?? 'string'}
              onChange={(e) => update(updateField(edge, name, { type: e.target.value }))}
              sx={{ minWidth: 110 }}
            >
              {TYPES.map((type) => (
                <MenuItem key={type} value={type}>
                  {type}
                </MenuItem>
              ))}
            </TextField>
            <IconButton
              aria-label={`Remove ${name}`}
              size="small"
              onClick={() => update(removeField(edge, name))}
            >
              <DeleteOutline fontSize="small" />
            </IconButton>
          </Stack>
          <TextField
            size="small"
            label="Description"
            value={schema.description ?? ''}
            onChange={(e) => update(updateField(edge, name, { description: e.target.value }))}
          />
          <CommitField
            size="small"
            label="Allowed values"
            helperText="Comma-separated; leave empty for any value."
            value={(schema.enum ?? []).join(', ')}
            onCommit={(text) => {
              const values = text
                .split(',')
                .map((v) => v.trim())
                .filter(Boolean);
              update(updateField(edge, name, { enum: values.length ? values : undefined }));
              return undefined;
            }}
          />
          <FormControlLabel
            control={
              <Checkbox
                size="small"
                checked={required.has(name)}
                onChange={(e) => update(setRequired(edge, name, e.target.checked))}
              />
            }
            label="Required"
          />
        </Stack>
      ))}
      <Button
        size="small"
        onClick={() => update(addField(edge, uniqueName('field', Object.keys(properties))))}
        sx={{ alignSelf: 'flex-start' }}
      >
        Add field
      </Button>

      <Button color="error" variant="outlined" onClick={() => actions.deleteEdge(source, fn)}>
        Delete edge
      </Button>
    </Stack>
  );
}
