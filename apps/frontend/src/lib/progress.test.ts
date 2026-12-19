import { describe, expect, it } from 'vitest';
import { events } from '../test/fixtures/acceptanceRun';
import { clarificationEvents, failureEvents } from '../test/fixtures/scenarios';
import { runAfter } from '../test/helpers';
import { describeProgress } from './progress';

function progressAfter(count: number): string {
  return describeProgress(runAfter(events.slice(0, count)));
}

describe('describeProgress', () => {
  it('follows a run from planning to completion', () => {
    expect(progressAfter(1)).toBe('Planning the request.');
    expect(progressAfter(2)).toBe('Running the plan: 0 of 9 steps finished.');
    expect(progressAfter(4)).toBe('Running the plan: 1 of 9 steps finished.');
    expect(progressAfter(events.length - 3)).toBe('Reconciling the evidence.');
    expect(progressAfter(events.length - 2)).toBe('Writing the answer.');
    expect(progressAfter(events.length - 1)).toBe('Storing the run.');
    expect(progressAfter(events.length)).toBe('Completed in 1.18 s.');
  });

  it('says when a run finished with gaps', () => {
    expect(describeProgress(runAfter(failureEvents))).toBe('Completed with gaps in 3.72 s.');
  });

  it('counts a skipped and a failed step as finished', () => {
    expect(describeProgress(runAfter(failureEvents.slice(0, 7)))).toBe('Reconciling the evidence.');
  });

  it('reports a clarification before and after the run ends', () => {
    expect(describeProgress(runAfter(clarificationEvents.slice(0, 2)))).toBe(
      'Asking for clarification.',
    );
    expect(describeProgress(runAfter(clarificationEvents))).toBe('Waiting for your clarification.');
  });

  it('reports a failed run with its reason', () => {
    const run = runAfter(events.slice(0, 2));

    expect(describeProgress({ ...run, failure: { code: 'INTERNAL', message: 'It broke.' } })).toBe(
      'The run failed: It broke.',
    );
    expect(describeProgress({ ...run, finished: true, status: 'failed' })).toBe('The run failed.');
  });
});
