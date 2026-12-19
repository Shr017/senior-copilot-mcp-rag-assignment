import { describe, expect, it } from 'vitest';
import { unwrapLines } from './text';

describe('unwrapLines', () => {
  it('rejoins the lines of a wrapped paragraph', () => {
    expect(unwrapLines('Pump alarms seldom come alone. A restriction on\nthe suction side.')).toBe(
      'Pump alarms seldom come alone. A restriction on the suction side.',
    );
  });

  it('keeps the blank line between paragraphs', () => {
    expect(unwrapLines('First\nparagraph.\n\nSecond\r\nparagraph.')).toBe(
      'First paragraph.\n\nSecond paragraph.',
    );
  });

  it('keeps list items on their own lines and rejoins their continuation', () => {
    const text = [
      'The usual chain is:',
      '1. Low Suction Pressure',
      '2. High Vibration, typically 2 to 10 minutes after',
      '   the suction pressure alarm',
      '- Check the strainer',
      '* Check the deaerator level',
    ].join('\n');

    expect(unwrapLines(text)).toBe(
      [
        'The usual chain is:',
        '1. Low Suction Pressure',
        '2. High Vibration, typically 2 to 10 minutes after the suction pressure alarm',
        '- Check the strainer',
        '* Check the deaerator level',
      ].join('\n'),
    );
  });

  it('keeps headings, table rows and quotations as lines', () => {
    const text =
      '## 4.2 Low Suction Pressure\nRespond at once.\n| Limit | Value |\n| Low | 2.5 bar |\nAfter the table.\n> Quoted';

    expect(unwrapLines(text)).toBe(text);
  });

  it('returns text without line breaks unchanged', () => {
    expect(unwrapLines('One line.')).toBe('One line.');
    expect(unwrapLines('')).toBe('');
  });
});
