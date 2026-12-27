import type { GraphEdge } from '../editor.types';

// The values an edge asks the LLM to collect, as JSON-schema properties plus a `required`
// list. These keep the two in step; every other key of a property is kept as it was.
export type FieldSchema = {
  type?: string;
  description?: string;
  enum?: string[];
  [key: string]: unknown;
};
export type Fields = Pick<GraphEdge, 'properties' | 'required'>;

const propertiesOf = (edge: GraphEdge) => (edge.properties ?? {}) as Record<string, FieldSchema>;

// Builds the update, dropping `properties` and `required` when they end up empty.
function fields(properties: Record<string, FieldSchema>, required: string[]): Fields {
  return {
    properties: Object.keys(properties).length ? properties : undefined,
    required: required.length ? required : undefined,
  };
}

export function renameField(edge: GraphEdge, from: string, to: string): Fields {
  if (!to || to === from || to in propertiesOf(edge))
    return { properties: edge.properties, required: edge.required };
  // Rebuilt key by key, so the field keeps its place in the list.
  const properties = Object.fromEntries(
    Object.entries(propertiesOf(edge)).map(([name, schema]) => [name === from ? to : name, schema]),
  );
  return fields(
    properties,
    (edge.required ?? []).map((name) => (name === from ? to : name)),
  );
}

export function updateField(edge: GraphEdge, name: string, schema: Partial<FieldSchema>): Fields {
  const next = { ...propertiesOf(edge)[name], ...schema };
  for (const key of Object.keys(schema)) if (schema[key] === undefined) delete next[key];
  return fields({ ...propertiesOf(edge), [name]: next }, edge.required ?? []);
}

export function setRequired(edge: GraphEdge, name: string, required: boolean): Fields {
  const rest = (edge.required ?? []).filter((n) => n !== name);
  return fields(propertiesOf(edge), required ? [...rest, name] : rest);
}

export function addField(edge: GraphEdge, name: string): Fields {
  return fields(
    { ...propertiesOf(edge), [name]: { type: 'string', description: '' } },
    edge.required ?? [],
  );
}

export function removeField(edge: GraphEdge, name: string): Fields {
  const { [name]: _removed, ...properties } = propertiesOf(edge);
  return fields(
    properties,
    (edge.required ?? []).filter((n) => n !== name),
  );
}
