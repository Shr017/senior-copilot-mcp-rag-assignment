// A readable view of a tool's input or output schema, with the raw JSON
// Schema available underneath for exact inspection.

import type { JsonObject } from '../../api/types';
import { listProperties } from '../../lib/jsonSchema';
import { Disclosure } from './Disclosure';
import { JsonView } from './JsonView';
import { SchemaProperties } from './SchemaProperties';
import './SchemaView.css';

interface SchemaViewProps {
  schema: JsonObject | null;
  /** Names the schema, for example "Input schema of search_assets". */
  label: string;
}

export function SchemaView({ schema, label }: SchemaViewProps) {
  if (schema === null) {
    return <p className="muted small">The server advertises no schema.</p>;
  }
  const properties = listProperties(schema, schema);
  return (
    <div className="schema">
      {properties.length > 0 ? (
        <SchemaProperties properties={properties} root={schema} />
      ) : (
        <p className="muted small">The schema declares no properties.</p>
      )}
      <Disclosure label="Raw JSON Schema">
        <JsonView value={schema} label={label} />
      </Disclosure>
    </div>
  );
}
