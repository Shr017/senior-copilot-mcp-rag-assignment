import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { RunEvent } from '../../api/events';
import { events } from '../../test/fixtures/acceptanceRun';
import { clarificationEvents, crashEvents, failureEvents } from '../../test/fixtures/scenarios';
import { runAfter } from '../../test/helpers';
import { RunProgress } from './RunProgress';

function progressLine(runEvents: RunEvent[]): HTMLElement {
  const { container } = render(<RunProgress run={runAfter(runEvents)} />);
  const line = container.querySelector<HTMLElement>('p.run-progress');
  if (line === null) {
    throw new Error('The progress line was not rendered');
  }
  return line;
}

describe('the progress line of a run', () => {
  it('is in the running state while steps are executed', () => {
    const line = progressLine(events.slice(0, 10));

    expect(line).toHaveTextContent('Running the plan: 1 of 9 steps finished.');
    expect(line).toHaveClass('tone-info');
  });

  it('is in the completed state when every step succeeded', () => {
    const line = progressLine(events);

    expect(line).toHaveTextContent('Completed in 1.18 s.');
    expect(line).toHaveClass('tone-success');
  });

  it('warns when the run completed with gaps', () => {
    expect(progressLine(failureEvents)).toHaveClass('tone-warning');
  });

  it('asks for attention when the copilot needs a clarification', () => {
    expect(progressLine(clarificationEvents)).toHaveClass('tone-attention');
  });

  it('is in the failed state when the run itself failed', () => {
    const line = progressLine(crashEvents);

    expect(line).toHaveTextContent(/^The run failed:/);
    expect(line).toHaveClass('tone-danger');
  });

  it('is announced politely as it changes', () => {
    expect(progressLine(events)).toHaveAttribute('aria-live', 'polite');
  });
});
