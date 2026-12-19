import { describe, expect, it } from 'vitest';
import { SERVER_COLOR_COUNT, serverColorIndex, serverMonogram } from './serverMark';

describe('serverMonogram', () => {
  it('takes the initials of the words in a server name', () => {
    expect(serverMonogram('alarm-management')).toBe('AM');
    expect(serverMonogram('maintenance-workorders')).toBe('MW');
    expect(serverMonogram('issue_tracker.v2-eu west')).toBe('ITV');
    expect(serverMonogram('')).toBe('');
  });
});

describe('serverColorIndex', () => {
  it('gives the three servers of the default configuration different colours', () => {
    const colors = ['alarm-management', 'maintenance-workorders', 'issue-tracker'].map(
      serverColorIndex,
    );

    expect(new Set(colors).size).toBe(3);
  });

  it('gives the same server the same colour every time', () => {
    expect(serverColorIndex('alarm-management')).toBe(serverColorIndex('alarm-management'));
  });

  it('stays within the colours that exist, whatever the name', () => {
    for (const name of ['', 'a', 'historian', 'Überwachung 7', 'x'.repeat(500)]) {
      const color = serverColorIndex(name);

      expect(Number.isInteger(color)).toBe(true);
      expect(color).toBeGreaterThanOrEqual(1);
      expect(color).toBeLessThanOrEqual(SERVER_COLOR_COUNT);
    }
  });
});
