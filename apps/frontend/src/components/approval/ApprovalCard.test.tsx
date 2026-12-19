import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { ApprovalOutcome } from '../../api/types';
import { newApprovalView, type ApprovalView } from '../../state/runState';
import {
  approval,
  APPROVAL_ID,
  executedOutcome,
  failedOutcome,
  rejectedOutcome,
} from '../../test/fixtures/scenarios';
import { ApprovalCard } from './ApprovalCard';

const pending = newApprovalView(approval);

function decided(outcome: ApprovalOutcome): ApprovalView {
  return { ...pending, approval: outcome.approval, output: outcome.output, error: outcome.error };
}

function renderCard(view: ApprovalView, runFinished: boolean) {
  const onDecide = vi.fn();
  render(<ApprovalCard view={view} runFinished={runFinished} onDecide={onDecide} />);
  return onDecide;
}

describe('ApprovalCard', () => {
  it('shows the server, the tool and the exact arguments of the write', () => {
    renderCard(pending, true);

    expect(
      screen.getByRole('region', {
        name: 'Approval request: issue-tracker.create_issue: Recurring high alarms on Boiler Feed Pump 101',
      }),
    ).toBeInTheDocument();
    expect(screen.getByText('issue-tracker')).toBeInTheDocument();
    expect(screen.getByText('create_issue')).toBeInTheDocument();

    const args = screen.getByRole('group', { name: 'Arguments of create_issue' });
    expect(args).toHaveTextContent('title: "Recurring high alarms on Boiler Feed Pump 101"');
    expect(args).toHaveTextContent('"alarm-management"');
  });

  it('keeps both buttons disabled until the run has finished', () => {
    renderCard(pending, false);

    const approve = screen.getByRole('button', { name: 'Approve' });

    expect(approve).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Reject' })).toBeDisabled();
    expect(approve).toHaveAccessibleDescription('You can decide once the run has finished.');
  });

  it('reports the decision once the run has finished', async () => {
    const onDecide = renderCard(pending, true);

    expect(screen.getByRole('button', { name: 'Approve' })).toHaveAccessibleDescription(
      /Nothing is written until you approve\. The request expires at 2026-07-01 08:15:00 UTC\./,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }));
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }));

    expect(onDecide.mock.calls).toEqual([
      [APPROVAL_ID, 'approve'],
      [APPROVAL_ID, 'reject'],
    ]);
  });

  it('disables the buttons while a decision is in flight', () => {
    renderCard({ ...pending, submitting: true }, true);

    expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Reject' })).toBeDisabled();
    expect(screen.getByText('Sending your decision.')).toBeInTheDocument();
  });

  it('shows an executed write with its result, and no buttons', () => {
    renderCard(decided(executedOutcome), true);

    expect(screen.getByText('Executed')).toBeInTheDocument();
    expect(screen.getByText(/carried out at 2026-07-01 08:01:00 UTC/)).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Result of the write' })).toHaveTextContent(
      'issue_number: 42',
    );
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();
  });

  it('shows a rejection', () => {
    renderCard(decided(rejectedOutcome), true);

    expect(screen.getByText('Rejected')).toBeInTheDocument();
    expect(screen.getByText(/Nothing was written/)).toBeInTheDocument();
  });

  it('shows a failed write with its error', () => {
    renderCard(decided(failedOutcome), true);

    expect(screen.getByText('Failed')).toBeInTheDocument();
    expect(screen.getByText('APPROVAL_INVALID')).toBeInTheDocument();
    expect(screen.getByText(/does not match the arguments/)).toBeInTheDocument();
  });

  it('shows an expired request with the reason the backend gave', () => {
    renderCard(
      {
        ...pending,
        approval: { ...approval, status: 'expired' },
        requestError: 'The approval cannot be decided: approval has expired.',
      },
      true,
    );

    expect(screen.getByText('Expired')).toBeInTheDocument();
    expect(screen.getByText(/approval has expired\./)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();
  });

  it('says that the result of a sent write is unknown and offers no second attempt', () => {
    renderCard({ ...pending, approval: { ...approval, status: 'executing' } }, true);

    expect(screen.getByText('Result unknown')).toBeInTheDocument();
    expect(screen.getByText(/It is not sent again\./)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();
  });

  it('keeps the buttons after a decision that could not be delivered', () => {
    renderCard({ ...pending, requestError: 'The copilot backend cannot be reached.' }, true);

    expect(
      screen.getByText('The decision was not accepted: The copilot backend cannot be reached.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve' })).toBeEnabled();
  });
});
