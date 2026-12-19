import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import type { ServerDescriptor } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { PADDING } from '../../lib/graphLayout';
import type { ApprovalView, RunView } from '../../state/runState';
import { newApprovalView } from '../../state/runState';
import { events } from '../../test/fixtures/acceptanceRun';
import { servers } from '../../test/fixtures/catalog';
import {
  approval,
  APPROVAL_ID,
  approvalEvents,
  approvalRunCompleted,
  clarificationEvents,
  crashEvents,
  crashFailure,
  failureEvents,
  recallEvents,
} from '../../test/fixtures/scenarios';
import { runAfter } from '../../test/helpers';
import { ExecutionPanel } from './ExecutionPanel';

const READY: Resource<ServerDescriptor[]> = { status: 'ready', data: servers };

interface HarnessProps {
  run: RunView | null;
  approvals?: Record<string, ApprovalView>;
  servers?: Resource<ServerDescriptor[]>;
  onDecide?: () => void;
}

/** Holds the selected step, as the application shell does. */
function Harness({ run, approvals = {}, servers: resource = READY, onDecide }: HarnessProps) {
  const [stepId, setStepId] = useState<string | null>(null);
  return (
    <ExecutionPanel
      run={run}
      approvals={approvals}
      servers={resource}
      selectedStepId={stepId}
      onStepSelect={setStepId}
      onDecide={onDecide ?? vi.fn()}
    />
  );
}

function node(stepId: string): HTMLElement {
  const element = document.getElementById(`step-${stepId}`);
  if (element === null) {
    throw new Error(`No element for step ${stepId}`);
  }
  return element;
}

describe('the execution graph', () => {
  it('shows server, tool, status, duration and attempts on every node', () => {
    render(<Harness run={runAfter(events)} />);

    const graph = screen.getByRole('group', { name: 'Execution graph' });
    expect(within(graph).getAllByRole('button')).toHaveLength(9);
    expect(node('correlation')).toHaveTextContent('Completed');
    expect(node('correlation')).toHaveTextContent('analyze_alarm_correlation');
    expect(node('correlation')).toHaveTextContent('alarm-management');
    expect(node('correlation')).toHaveTextContent('642 ms, 2 attempts');
    expect(node('maintenance')).toHaveTextContent('maintenance-workorders');
    expect(node('documents')).toHaveTextContent('document retrieval');
    expect(node('documents')).toHaveTextContent('document index');
  });

  it('places the nodes in columns by dependency depth and draws the edges', () => {
    const { container } = render(<Harness run={runAfter(events)} />);

    const left = (stepId: string) => node(stepId).parentElement?.style.left;

    expect(left('asset')).toBe(`${PADDING}px`);
    expect(left('summary')).toBe(left('latest'));
    expect(left('recommendations')).toBe(left('documents'));
    expect(left('summary')).not.toBe(left('asset'));
    expect(container.querySelectorAll('path.graph__edge')).toHaveLength(9);
  });

  it('draws an edge in the state of the step it leads to', () => {
    // The first step has completed, the six that need it are running, and the
    // two after those have not started.
    const { container, rerender } = render(<Harness run={runAfter(events.slice(0, 10))} />);
    const link = (from: string, to: string) => {
      const element = container.querySelector(`[data-from="${from}"][data-to="${to}"]`);
      if (element === null) {
        throw new Error(`No edge from ${from} to ${to}`);
      }
      return element;
    };

    expect(container.querySelectorAll('.graph__link--flowing')).toHaveLength(6);
    expect(link('asset', 'correlation')).toHaveClass('tone-info', 'graph__link--flowing');
    expect(link('latest', 'recommendations')).toHaveClass('tone-neutral', 'graph__link--idle');

    rerender(<Harness run={runAfter(events)} />);

    expect(container.querySelectorAll('.graph__link--flowing, .graph__link--idle')).toHaveLength(0);
    expect(link('asset', 'correlation')).toHaveClass('tone-success');
    expect(link('latest', 'recommendations')).toHaveClass('tone-success');
  });

  it('leaves the edge into a skipped step idle and marks the edges of the selected step', async () => {
    const { container } = render(<Harness run={runAfter(failureEvents)} />);
    const link = container.querySelector('[data-from="latest"][data-to="recommendations"]');

    expect(link).toHaveClass('tone-muted', 'graph__link--idle');
    expect(link).not.toHaveClass('graph__link--active');

    await userEvent.click(node('recommendations'));

    expect(link).toHaveClass('graph__link--active');
  });

  it('shows the live state of each step while events arrive', () => {
    render(<Harness run={runAfter(failureEvents.slice(0, 5))} />);

    expect(node('latest')).toHaveTextContent('Retrying');
    expect(node('latest')).toHaveTextContent('Attempt 2 failed: UPSTREAM_UNAVAILABLE');
    expect(node('recommendations')).toHaveTextContent('Pending');
    expect(node('recommendations')).toHaveTextContent('Not started');
  });

  it('shows running, failed, skipped and awaiting approval by name', () => {
    const { rerender } = render(<Harness run={runAfter(failureEvents.slice(0, 3))} />);
    expect(node('latest')).toHaveTextContent('Running');

    rerender(<Harness run={runAfter(failureEvents)} />);
    expect(node('latest')).toHaveTextContent('Failed');
    expect(node('recommendations')).toHaveTextContent('Skipped');

    rerender(<Harness run={runAfter(approvalEvents)} />);
    expect(node('create')).toHaveTextContent('Awaiting approval');
  });
});

describe('the step detail', () => {
  it('opens when a node is selected and marks the node as pressed', async () => {
    render(<Harness run={runAfter(events)} />);

    expect(screen.getByText(/Select a step to inspect/)).toBeInTheDocument();
    await userEvent.click(node('correlation'));

    expect(node('correlation')).toHaveAttribute('aria-pressed', 'true');
    const detail = screen.getByRole('region', { name: 'Step correlation' });
    expect(detail).toHaveTextContent('Find alarms that follow one another');
    expect(detail).toHaveTextContent('Depends onasset');
    expect(detail).toHaveTextContent('Attempts2');
    expect(detail).toHaveTextContent('Upstream attempts3');
    expect(detail).toHaveTextContent('Upstream status200');
    expect(detail).toHaveTextContent('Trace ID4bf92f3577b34da6a3ce929d0e0e4736');
    expect(detail).toHaveTextContent('Echoed by source system4bf92f3577b34da6a3ce929d0e0e4736');
    expect(detail).toHaveTextContent('Evidence IDT5');
    expect(detail).toHaveTextContent('Duration642 ms');
  });

  it('shows the resolved arguments and the output as JSON', async () => {
    render(<Harness run={runAfter(events)} />);

    await userEvent.click(node('asset'));

    expect(screen.getByRole('group', { name: 'Arguments of step asset' })).toHaveTextContent(
      'query: "Boiler Feed Pump 101"',
    );
    expect(screen.getByRole('group', { name: 'Output of step asset' })).toHaveTextContent(
      'count: 1',
    );
  });

  it('shows the error, the retries and the upstream status of a failed step', async () => {
    render(<Harness run={runAfter(failureEvents)} />);

    await userEvent.click(node('latest'));

    const detail = screen.getByRole('region', { name: 'Step latest' });
    expect(detail).toHaveTextContent('UPSTREAM_UNAVAILABLE The alarm API answered 503');
    expect(detail).toHaveTextContent('Retryableyes');
    expect(detail).toHaveTextContent('Upstream status503');
    expect(detail).toHaveTextContent(
      'Attempt 1 failed with UPSTREAM_TIMEOUT: The alarm API did not answer within 5 seconds. ' +
        'Retried after 500 ms.',
    );
    expect(detail).toHaveTextContent('The step produced no output.');
  });

  it('shows why a step was skipped', async () => {
    render(<Harness run={runAfter(failureEvents)} />);

    await userEvent.click(node('recommendations'));

    const detail = screen.getByRole('region', { name: 'Step recommendations' });
    expect(detail).toHaveTextContent('Step latest (get_alarms) ended as failed');
    expect(detail).toHaveTextContent('No arguments were resolved.');
  });

  it('offers the schemas of the tool the step called', async () => {
    render(<Harness run={runAfter(events)} />);

    await userEvent.click(node('summary'));
    await userEvent.click(screen.getByRole('button', { name: 'Input schema' }));

    expect(screen.getByText('time_range')).toBeInTheDocument();
  });

  it('explains when no schema can be shown', async () => {
    const run = runAfter(events);
    const { rerender } = render(<Harness run={run} />);

    await userEvent.click(node('documents'));
    expect(screen.getByText(/not on an MCP server/)).toBeInTheDocument();

    await userEvent.click(node('trend'));
    expect(screen.getByText(/does not list alarm-management.get_alarm_trends/)).toBeInTheDocument();

    rerender(<Harness run={run} servers={{ status: 'loading' }} />);
    expect(screen.getByText('Loading the tool schemas.')).toBeInTheDocument();

    rerender(<Harness run={run} servers={{ status: 'error', message: 'Backend down.' }} />);
    expect(screen.getByText(/could not be loaded: Backend down\./)).toBeInTheDocument();
  });

  it('shows the approval of a write with its decision buttons', async () => {
    const onDecide = vi.fn();
    const approvals = { [APPROVAL_ID]: newApprovalView(approval) };
    const run = runAfter([...approvalEvents, approvalRunCompleted]);
    render(<Harness run={run} approvals={approvals} onDecide={onDecide} />);

    await userEvent.click(node('create'));
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }));

    expect(onDecide).toHaveBeenCalledExactlyOnceWith(APPROVAL_ID, 'reject');
  });

  it('says when a step was replayed from a stored run', async () => {
    render(<Harness run={runAfter(recallEvents)} />);

    expect(screen.getByText(/replayed from the stored run that the request/)).toBeInTheDocument();
    await userEvent.click(node('asset'));

    expect(screen.getByText(/the tool was not called again/)).toBeInTheDocument();
  });
});

describe('the timeline', () => {
  it('shows one row per step with a bar for each step that ran', async () => {
    const { container } = render(<Harness run={runAfter(failureEvents)} />);

    await userEvent.click(screen.getByRole('button', { name: 'Timeline' }));

    const timeline = screen.getByRole('group', { name: 'Execution timeline' });
    expect(within(timeline).getAllByRole('button')).toHaveLength(2);
    expect(node('latest')).toHaveTextContent('get_alarms');
    expect(node('latest')).toHaveTextContent('Failed');
    expect(node('recommendations')).toHaveTextContent('Skipped');
    expect(container.querySelectorAll('.timeline__bar')).toHaveLength(1);
    expect(timeline).toHaveTextContent('3.50 s');
    expect(screen.queryByRole('group', { name: 'Execution graph' })).not.toBeInTheDocument();
  });

  it('positions the bars on a common axis and selects a step', async () => {
    const { container } = render(<Harness run={runAfter(events)} />);
    await userEvent.click(screen.getByRole('button', { name: 'Timeline' }));

    const bar = container.querySelector<HTMLElement>('#step-asset .timeline__bar');
    expect(bar?.style.left).toBe('0%');
    expect(Number.parseFloat(bar?.style.width ?? '')).toBeCloseTo((142 / 802) * 100);

    await userEvent.click(node('trend'));

    expect(node('trend')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('region', { name: 'Step trend' })).toBeInTheDocument();
  });
});

describe('the run summary and its states', () => {
  it('shows the request, status, duration, trace and plan of the run', async () => {
    render(<Harness run={runAfter(events)} />);

    expect(screen.getByText(/Investigate recurring high-severity alarms/)).toBeInTheDocument();
    expect(screen.getByText('1.18 s')).toBeInTheDocument();
    expect(screen.getByText('4bf92f3577b34da6a3ce929d0e0e4736')).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole('button', {
        name: 'Plan: investigate_asset_alarms, 9 steps, rule-based planner',
      }),
    );

    expect(screen.getByText(/counted back from the reference time/)).toBeInTheDocument();
    expect(
      screen.getByText(/2026-04-02 00:00:00 UTC to 2026-07-01 00:00:00 UTC/),
    ).toBeInTheDocument();
  });

  it('shows the empty state before any run', () => {
    render(<Harness run={null} />);

    expect(screen.getByText('No run yet')).toBeInTheDocument();
  });

  it('shows a loading state while the request is being planned', () => {
    render(<Harness run={runAfter(events.slice(0, 1))} />);

    expect(screen.getByText('Planning the request')).toBeInTheDocument();
    expect(screen.getByText('In progress')).toBeInTheDocument();
    expect(screen.getByText('still running')).toBeInTheDocument();
  });

  it('says when nothing was executed because of a clarification', () => {
    render(<Harness run={runAfter(clarificationEvents)} />);

    expect(screen.getByText(/the copilot asked for clarification/)).toBeInTheDocument();
  });

  it('shows the reason when the run failed before it had steps', () => {
    const run = runAfter(events.slice(0, 1));
    render(<Harness run={{ ...run, failure: { code: 'INTERNAL', message: 'It broke.' } }} />);

    expect(screen.getByRole('alert')).toHaveTextContent('The run failed');
    expect(screen.getByRole('alert')).toHaveTextContent('It broke.');
    expect(screen.queryByText('This run has no steps.')).not.toBeInTheDocument();
  });

  it('shows the reason and the steps done until then when the run failed later', () => {
    render(<Harness run={runAfter(crashEvents)} />);

    expect(screen.getByRole('alert')).toHaveTextContent(crashFailure.message);
    expect(screen.getByText('Failed')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /search_assets/ })).toBeInTheDocument();
  });
});
