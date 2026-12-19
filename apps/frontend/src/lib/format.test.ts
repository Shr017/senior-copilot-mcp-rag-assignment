import { describe, expect, it } from 'vitest';
import {
  capitalize,
  formatCount,
  formatDuration,
  formatScore,
  formatTimestamp,
  humanize,
} from './format';

describe('formatDuration', () => {
  it.each([
    [0, '0 ms'],
    [84.6, '85 ms'],
    [999, '999 ms'],
    [1000, '1.00 s'],
    [2314.2, '2.31 s'],
    [72_400, '1 min 12 s'],
  ])('formats %d ms as %s', (milliseconds, expected) => {
    expect(formatDuration(milliseconds)).toBe(expected);
  });

  it('says when a step has no timing', () => {
    expect(formatDuration(null)).toBe('no timing');
  });
});

describe('formatTimestamp', () => {
  it('shows the time in UTC, to the second', () => {
    expect(formatTimestamp('2026-07-01T08:15:42.918273Z')).toBe('2026-07-01 08:15:42 UTC');
    expect(formatTimestamp('2026-07-01T10:15:42+02:00')).toBe('2026-07-01 08:15:42 UTC');
  });

  it('handles a missing and an unreadable value', () => {
    expect(formatTimestamp(null)).toBe('not recorded');
    expect(formatTimestamp('yesterday')).toBe('yesterday');
  });
});

describe('small formatters', () => {
  it('formats scores with three decimals', () => {
    expect(formatScore(0.84125)).toBe('0.841');
    expect(formatScore(null)).toBe('-');
  });

  it('chooses the singular or the plural of a noun', () => {
    expect(formatCount(1, 'attempt')).toBe('1 attempt');
    expect(formatCount(3, 'attempt')).toBe('3 attempts');
    expect(formatCount(0, 'key')).toBe('0 keys');
    expect(formatCount(2, 'entry', 'entries')).toBe('2 entries');
  });

  it('turns identifiers into words', () => {
    expect(humanize('operating_procedure')).toBe('operating procedure');
    expect(capitalize('superseded')).toBe('Superseded');
    expect(capitalize('')).toBe('');
  });
});
