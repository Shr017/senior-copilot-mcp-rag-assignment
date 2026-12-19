// Reads JSON Schema documents, as MCP servers advertise them for tool inputs
// and outputs, into the few facts the schema viewer shows: the properties of
// an object, a readable type for each, and its constraints.

import type { JsonObject } from '../api/types';
import { isRecord } from './guards';

const REF_PREFIXES = ['#/$defs/', '#/definitions/'];
const MAX_REF_HOPS = 8;
const MAX_DEPTH = 8;
const CONSTRAINT_KEYS = [
  'format',
  'default',
  'minimum',
  'maximum',
  'exclusiveMinimum',
  'exclusiveMaximum',
  'minLength',
  'maxLength',
  'pattern',
  'minItems',
  'maxItems',
];

export interface SchemaProperty {
  name: string;
  schema: JsonObject;
  required: boolean;
}

function lookUp(reference: string, root: JsonObject): JsonObject | null {
  for (const prefix of REF_PREFIXES) {
    if (reference.startsWith(prefix)) {
      const definitions = root[prefix.slice(2, -1)];
      const target = isRecord(definitions) ? definitions[reference.slice(prefix.length)] : null;
      return isRecord(target) ? target : null;
    }
  }
  return null;
}

/** Follow local `$ref` pointers until a schema that is not a reference. */
export function resolveSchema(schema: JsonObject, root: JsonObject): JsonObject {
  let current = schema;
  for (let hop = 0; hop < MAX_REF_HOPS; hop += 1) {
    const reference = current.$ref;
    if (typeof reference !== 'string') {
      return current;
    }
    const target = lookUp(reference, root);
    if (target === null) {
      return current;
    }
    current = target;
  }
  return current;
}

function alternatives(schema: JsonObject): JsonObject[] {
  const options = schema.anyOf ?? schema.oneOf;
  return Array.isArray(options) ? options.filter(isRecord) : [];
}

/**
 * Describe the type of a schema in one short phrase, such as "string[] | null".
 *
 * `depth` counts the nesting already followed. It bounds the recursion, so a
 * schema that refers to itself cannot loop.
 */
export function describeType(schema: JsonObject, root: JsonObject, depth = 0): string {
  if (depth > MAX_DEPTH) {
    return 'any';
  }
  const resolved = resolveSchema(schema, root);
  if (Array.isArray(resolved.enum)) {
    return resolved.enum.map((option) => JSON.stringify(option)).join(' | ');
  }
  if ('const' in resolved) {
    return JSON.stringify(resolved.const);
  }
  const options = alternatives(resolved);
  if (options.length > 0) {
    return options.map((option) => describeType(option, root, depth + 1)).join(' | ');
  }
  if (resolved.type === 'array') {
    const items = isRecord(resolved.items) ? describeType(resolved.items, root, depth + 1) : 'any';
    return items.includes(' | ') ? `(${items})[]` : `${items}[]`;
  }
  if (Array.isArray(resolved.type)) {
    return resolved.type.join(' | ');
  }
  if (typeof resolved.type === 'string') {
    return resolved.type;
  }
  return isRecord(resolved.properties) ? 'object' : 'any';
}

/**
 * List the properties a schema describes.
 *
 * For an array the properties of its items are listed, and for a nullable
 * object those of the object, so nested structures can be opened in place.
 */
export function listProperties(schema: JsonObject, root: JsonObject, depth = 0): SchemaProperty[] {
  if (depth > MAX_DEPTH) {
    return [];
  }
  const resolved = resolveSchema(schema, root);
  if (isRecord(resolved.properties)) {
    const required = Array.isArray(resolved.required) ? resolved.required : [];
    return Object.entries(resolved.properties)
      .filter((entry): entry is [string, JsonObject] => isRecord(entry[1]))
      .map(([name, property]) => ({
        name,
        schema: property,
        required: required.includes(name),
      }));
  }
  if (isRecord(resolved.items)) {
    return listProperties(resolved.items, root, depth + 1);
  }
  for (const option of alternatives(resolved)) {
    const properties = listProperties(option, root, depth + 1);
    if (properties.length > 0) {
      return properties;
    }
  }
  return [];
}

/** List the constraints of a schema as "name: value" phrases. */
export function describeConstraints(schema: JsonObject, root: JsonObject): string[] {
  const resolved = resolveSchema(schema, root);
  return CONSTRAINT_KEYS.filter((key) => key in resolved).map(
    (key) => `${key}: ${JSON.stringify(resolved[key])}`,
  );
}

/** Return the description of a schema, looking through a reference if needed. */
export function describeSchema(schema: JsonObject, root: JsonObject): string | null {
  const own = schema.description;
  if (typeof own === 'string') {
    return own;
  }
  const resolved = resolveSchema(schema, root).description;
  return typeof resolved === 'string' ? resolved : null;
}
