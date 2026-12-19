import { describe, expect, it } from 'vitest';
import { events } from '../test/fixtures/acceptanceRun';
import { parseRunEvent } from './events';

describe('parseRunEvent', () => {
  it('returns the event when the envelope is complete', () => {
    const [first] = events;

    expect(parseRunEvent(JSON.stringify(first))).toEqual(first);
  });

  it('passes on an event type it does not know', () => {
    const text = JSON.stringify({
      type: 'tool_progress',
      run_id: 'run-1',
      sequence: 3,
      timestamp: '2026-07-01T08:00:00Z',
      data: {},
    });

    expect(parseRunEvent(text)).toMatchObject({ type: 'tool_progress', sequence: 3 });
  });

  it.each([
    ['text that is not JSON', 'not json'],
    ['a JSON value that is not an object', '[1, 2]'],
    ['a missing run identifier', '{"type":"x","sequence":1,"timestamp":"t","data":{}}'],
    [
      'a sequence that is not a number',
      '{"type":"x","run_id":"r","sequence":"1","timestamp":"t","data":{}}',
    ],
    [
      'data that is not an object',
      '{"type":"x","run_id":"r","sequence":1,"timestamp":"t","data":null}',
    ],
  ])('returns null for %s', (_case, text) => {
    expect(parseRunEvent(text)).toBeNull();
  });
});
