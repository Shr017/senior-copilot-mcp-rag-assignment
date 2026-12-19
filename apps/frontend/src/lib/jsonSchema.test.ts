import { describe, expect, it } from 'vitest';
import type { JsonObject } from '../api/types';
import { alarmSummaryTool } from '../test/fixtures/catalog';
import {
  describeConstraints,
  describeSchema,
  describeType,
  listProperties,
  resolveSchema,
} from './jsonSchema';

const root = alarmSummaryTool.input_schema;

function property(name: string): JsonObject {
  const found = listProperties(root, root).find((candidate) => candidate.name === name);
  if (found === undefined) {
    throw new Error(`The schema has no property ${name}`);
  }
  return found.schema;
}

describe('listProperties', () => {
  it('lists the properties of an object and marks the required ones', () => {
    expect(listProperties(root, root).map((item) => [item.name, item.required])).toEqual([
      ['asset_ids', false],
      ['time_range', true],
      ['severity', false],
      ['limit', false],
    ]);
  });

  it('follows a reference to the properties of the definition', () => {
    expect(listProperties(property('time_range'), root).map((item) => item.name)).toEqual([
      'start_time',
      'end_time',
    ]);
  });

  it('lists the item properties of an array and of a nullable object', () => {
    const items = { type: 'array', items: { $ref: '#/$defs/TimeRange' } };
    const nullable = { anyOf: [{ type: 'null' }, { $ref: '#/$defs/TimeRange' }] };

    expect(listProperties(items, root)).toHaveLength(2);
    expect(listProperties(nullable, root)).toHaveLength(2);
  });

  it('returns nothing for a scalar', () => {
    expect(listProperties(property('limit'), root)).toEqual([]);
  });

  it('stops at a schema that refers to itself', () => {
    const loop = { $defs: { Loop: { anyOf: [{ $ref: '#/$defs/Loop' }] } } };

    expect(listProperties({ $ref: '#/$defs/Loop' }, loop)).toEqual([]);
    expect(describeType({ $ref: '#/$defs/Loop' }, loop)).toBe('any');
  });
});

describe('describeType', () => {
  it.each([
    ['limit', 'integer'],
    ['asset_ids', 'string[] | null'],
    ['time_range', 'object'],
    ['severity', '("low" | "medium" | "high" | "critical")[]'],
  ])('describes %s as %s', (name, expected) => {
    expect(describeType(property(name), root)).toBe(expected);
  });

  it('describes constants, type lists, untyped arrays and unknown schemas', () => {
    expect(describeType({ const: 'fixed' }, root)).toBe('"fixed"');
    expect(describeType({ type: ['string', 'null'] }, root)).toBe('string | null');
    expect(describeType({ type: 'array' }, root)).toBe('any[]');
    expect(describeType({ properties: {} }, root)).toBe('object');
    expect(describeType({}, root)).toBe('any');
  });
});

describe('resolveSchema', () => {
  it('leaves a reference it cannot resolve as it is', () => {
    const external = { $ref: 'https://example.com/schema.json' };
    const dangling = { $ref: '#/$defs/Missing' };

    expect(resolveSchema(external, root)).toBe(external);
    expect(resolveSchema(dangling, root)).toBe(dangling);
  });

  it('resolves the older "definitions" keyword as well', () => {
    const legacy = { definitions: { Name: { type: 'string' } } };

    expect(resolveSchema({ $ref: '#/definitions/Name' }, legacy)).toEqual({ type: 'string' });
  });
});

describe('descriptions and constraints', () => {
  it('lists the constraints of a property', () => {
    expect(describeConstraints(property('limit'), root)).toEqual([
      'default: 20',
      'minimum: 1',
      'maximum: 100',
    ]);
    expect(describeConstraints(property('severity'), root)).toEqual([]);
  });

  it('prefers the description at the property over the one behind a reference', () => {
    const described = { $ref: '#/$defs/TimeRange', description: 'Own text.' };

    expect(describeSchema(described, root)).toBe('Own text.');
    expect(describeSchema(property('time_range'), root)).toBe('The period to analyse.');
    expect(describeSchema(property('limit'), root)).toBeNull();
  });
});
