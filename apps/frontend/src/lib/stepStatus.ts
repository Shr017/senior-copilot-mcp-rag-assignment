// How each step status is named and drawn. A status is always shown with its
// label and icon, never by colour alone.

import type { StepStatus } from '../api/types';
import type { IconName } from '../components/icons/Icon';

export type Tone =
  'neutral' | 'info' | 'warning' | 'success' | 'danger' | 'muted' | 'attention' | 'critical';

export interface StatusInfo {
  label: string;
  icon: IconName;
  tone: Tone;
}

export const STEP_STATUS: Record<StepStatus, StatusInfo> = {
  pending: { label: 'Pending', icon: 'clock', tone: 'neutral' },
  running: { label: 'Running', icon: 'spinner', tone: 'info' },
  retrying: { label: 'Retrying', icon: 'refresh', tone: 'warning' },
  completed: { label: 'Completed', icon: 'check', tone: 'success' },
  failed: { label: 'Failed', icon: 'cross', tone: 'danger' },
  skipped: { label: 'Skipped', icon: 'skip', tone: 'muted' },
  awaiting_approval: { label: 'Awaiting approval', icon: 'pause', tone: 'attention' },
  rejected: { label: 'Rejected', icon: 'ban', tone: 'critical' },
};

const ENDED: ReadonlySet<StepStatus> = new Set([
  'completed',
  'failed',
  'skipped',
  'awaiting_approval',
  'rejected',
]);

/** True when the executor will not touch the step again during the run. */
export function hasEnded(status: StepStatus): boolean {
  return ENDED.has(status);
}
