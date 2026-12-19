import { describe, expect, it } from 'vitest';
import type { StepStatus } from '../api/types';
import { hasEnded, STEP_STATUS } from './stepStatus';

describe('step statuses', () => {
  it('gives every status a label and an icon of its own', () => {
    const infos = Object.values(STEP_STATUS);

    expect(new Set(infos.map((info) => info.label)).size).toBe(infos.length);
    expect(new Set(infos.map((info) => info.icon)).size).toBe(infos.length);
    expect(new Set(infos.map((info) => info.tone)).size).toBe(infos.length);
  });

  it('knows which statuses end a step', () => {
    const ended = (Object.keys(STEP_STATUS) as StepStatus[]).filter(hasEnded);

    expect(ended).toEqual(['completed', 'failed', 'skipped', 'awaiting_approval', 'rejected']);
  });
});
