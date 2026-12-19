// Folds one run event into the view of its run. The execution view is built
// from these events alone, in the order the backend numbers them.

import type { RunEvent } from '../api/events';
import type { StepRun } from '../api/types';
import { newStepView, pendingStep, type RunView, type StepView } from './runState';

function changeStep(run: RunView, stepId: string, change: (view: StepView) => StepView): RunView {
  const view = run.steps[stepId];
  if (view === undefined) {
    return run;
  }
  return { ...run, steps: { ...run.steps, [stepId]: change(view) } };
}

/** Store the backend's record of a step, adding the step if the plan did not list it. */
function putStep(run: RunView, step: StepRun, replayed: boolean): RunView {
  const existing = run.steps[step.step_id];
  const view: StepView =
    existing === undefined
      ? newStepView(step, replayed)
      : { ...existing, step, replayed: existing.replayed || replayed };
  return {
    ...run,
    stepOrder: existing === undefined ? [...run.stepOrder, step.step_id] : run.stepOrder,
    steps: { ...run.steps, [step.step_id]: view },
  };
}

function applyEvent(run: RunView, event: RunEvent): RunView {
  switch (event.type) {
    case 'plan_created': {
      const { plan } = event.data;
      return {
        ...run,
        plan,
        replayed: event.data.replayed === true,
        stepOrder: plan.steps.map((step) => step.id),
        steps: Object.fromEntries(
          plan.steps.map((step) => [step.id, newStepView(pendingStep(step))]),
        ),
      };
    }
    case 'clarification_requested':
      return { ...run, clarification: event.data };
    case 'step_started':
      return changeStep(run, event.data.step_id, (view) => ({
        ...view,
        step: {
          ...view.step,
          status: 'running',
          arguments: event.data.arguments,
          attempts: event.data.attempt,
          started_at: event.timestamp,
        },
      }));
    case 'step_retrying': {
      const { step_id, attempt, error, delay_ms } = event.data;
      return changeStep(run, step_id, (view) => ({
        ...view,
        step: { ...view.step, status: 'retrying', attempts: attempt },
        retries: [...view.retries, { attempt, error, delayMs: delay_ms }],
      }));
    }
    case 'step_completed':
    case 'step_failed':
    case 'step_skipped':
      return putStep(run, event.data.step, event.data.replayed === true);
    case 'approval_required':
      return putStep(run, event.data.step, false);
    case 'evidence_ready':
      return { ...run, evidence: event.data.evidence };
    case 'answer_completed':
      // The final step records carry the evidence identifiers, which are
      // assigned only after every step has finished.
      return event.data.steps.reduce<RunView>((current, step) => putStep(current, step, false), {
        ...run,
        answer: event.data.answer,
      });
    case 'run_failed':
      return { ...run, failure: event.data.error };
    case 'run_completed':
      return {
        ...run,
        finished: true,
        status: event.data.status,
        durationMs: event.data.duration_ms,
      };
    default:
      return run;
  }
}

/**
 * Return the run as it stands after `event`.
 *
 * An event that is not newer than the last one applied is dropped, so a
 * repeated delivery changes nothing. An unknown event type leaves the run's
 * content as it was.
 */
export function foldEvent(run: RunView, event: RunEvent): RunView {
  if (event.sequence <= run.lastSequence) {
    return run;
  }
  return {
    ...applyEvent(run, event),
    lastSequence: event.sequence,
    lastEventAt: event.timestamp,
  };
}
