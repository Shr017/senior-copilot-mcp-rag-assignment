import { describe, expect, it } from 'vitest';
import { newStepView } from '../state/runState';
import { steps } from '../test/fixtures/acceptanceRun';
import { awaitingStep, failedStep, failureEvents, skippedStep } from '../test/fixtures/scenarios';
import { runAfter } from '../test/helpers';
import { describeStep } from './stepSummary';

describe('describeStep', () => {
  it('shows duration and attempts of a step that ran', () => {
    const correlation = steps[4];
    if (correlation === undefined) {
      throw new Error('The fixture is too short');
    }

    expect(describeStep(newStepView(correlation))).toBe('642 ms, 2 attempts');
    expect(describeStep(newStepView(failedStep))).toBe('3.50 s, 3 attempts');
  });

  it('shows the attempt and the error code while a step is retried', () => {
    const view = runAfter(failureEvents.slice(0, 5)).steps.latest;

    expect(view && describeStep(view)).toBe('Attempt 2 failed: UPSTREAM_UNAVAILABLE');
    expect(describeStep(newStepView({ ...failedStep, status: 'retrying' }))).toBe(
      'Attempt 3 failed',
    );
  });

  it('explains why a step has no timing', () => {
    const running = runAfter(failureEvents.slice(0, 3)).steps.latest;
    const pending = runAfter(failureEvents.slice(0, 2)).steps.latest;

    expect(pending && describeStep(pending)).toBe('Not started');
    expect(running && describeStep(running)).toBe('Attempt 1 in progress');
    expect(describeStep(newStepView(skippedStep))).toBe('Not run');
    expect(describeStep(newStepView(awaitingStep))).toBe('Waiting for a decision');
    expect(describeStep(newStepView({ ...awaitingStep, status: 'rejected' }))).toBe(
      'Not carried out',
    );
  });
});
