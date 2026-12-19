// One sentence that says where a run stands, for the live status line.

import { orderedSteps, type RunView } from '../state/runState';
import { formatDuration } from './format';
import { hasEnded } from './stepStatus';

function describeFinished(run: RunView): string {
  const duration = formatDuration(run.durationMs);
  switch (run.status) {
    case 'completed':
      return `Completed in ${duration}.`;
    case 'partial':
      return `Completed with gaps in ${duration}.`;
    case 'clarification':
      return 'Waiting for your clarification.';
    default:
      return 'The run failed.';
  }
}

export function describeProgress(run: RunView): string {
  if (run.failure !== null) {
    return `The run failed: ${run.failure.message}`;
  }
  if (run.finished) {
    return describeFinished(run);
  }
  if (run.clarification !== null) {
    return 'Asking for clarification.';
  }
  if (run.plan === null) {
    return 'Planning the request.';
  }
  if (run.answer !== null) {
    return 'Storing the run.';
  }
  if (run.evidence !== null) {
    return 'Writing the answer.';
  }
  const steps = orderedSteps(run);
  const ended = steps.filter((view) => hasEnded(view.step.status)).length;
  if (ended === steps.length) {
    return 'Reconciling the evidence.';
  }
  return `Running the plan: ${ended} of ${steps.length} steps finished.`;
}
