// The properties of one JSON Schema object as a list: name, type, whether it
// is required, description and constraints. A property that is itself an
// object or a list of objects can be opened to show its own properties.

import type { JsonObject } from '../../api/types';
import { formatCount } from '../../lib/format';
import {
  describeConstraints,
  describeSchema,
  describeType,
  listProperties,
  type SchemaProperty,
} from '../../lib/jsonSchema';
import { Disclosure } from './Disclosure';

interface SchemaPropertiesProps {
  properties: SchemaProperty[];
  /** The whole schema document, in which `$ref` pointers are resolved. */
  root: JsonObject;
}

export function SchemaProperties({ properties, root }: SchemaPropertiesProps) {
  return (
    <ul className="schema__properties">
      {properties.map((property) => {
        const description = describeSchema(property.schema, root);
        const constraints = describeConstraints(property.schema, root);
        const nested = listProperties(property.schema, root);
        return (
          <li key={property.name} className="schema__property">
            <div className="schema__signature">
              <code className="schema__name">{property.name}</code>
              <code className="schema__type">{describeType(property.schema, root)}</code>
              <span className="schema__requirement">
                {property.required ? 'required' : 'optional'}
              </span>
            </div>
            {description !== null && <p className="schema__description">{description}</p>}
            {constraints.length > 0 && (
              <p className="schema__constraints mono">{constraints.join(', ')}</p>
            )}
            {nested.length > 0 && (
              <Disclosure label={formatCount(nested.length, 'nested field')}>
                <SchemaProperties properties={nested} root={root} />
              </Disclosure>
            )}
          </li>
        );
      })}
    </ul>
  );
}
