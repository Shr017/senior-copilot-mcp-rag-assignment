// The one-line summary under a step in the graph and the timeline: timing and
// attempts once the step has run, and the reason it is waiting before that.

import type { StepView } from '../state/runState';
import { formatCount, formatDuration } from './format';

export function describeStep(view: StepView): string {
  const { step, retries } = view;
  switch (step.status) {
    case 'pending':
      return 'Not started';
    case 'running':
      return `Attempt ${step.attempts} in progress`;
    case 'retrying': {
      const last = retries.at(-1);
      return last === undefined
        ? `Attempt ${step.attempts} failed`
        : `Attempt ${last.attempt} failed: ${last.error.code}`;
    }
    case 'completed':
    case 'failed':
      return `${formatDuration(step.duration_ms)}, ${formatCount(step.attempts, 'attempt')}`;
    case 'skipped':
      return 'Not run';
    case 'awaiting_approval':
      return 'Waiting for a decision';
    case 'rejected':
      return 'Not carried out';
  }
}
