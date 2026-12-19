import { describe, expect, it } from 'vitest';
import { serverMonogram } from './serverMark';

describe('serverMonogram', () => {
  it('takes the initials of the words in a server name', () => {
    expect(serverMonogram('alarm-management')).toBe('AM');
    expect(serverMonogram('maintenance-workorders')).toBe('MW');
    expect(serverMonogram('issue_tracker.v2-eu west')).toBe('ITV');
    expect(serverMonogram('')).toBe('');
  });
});
