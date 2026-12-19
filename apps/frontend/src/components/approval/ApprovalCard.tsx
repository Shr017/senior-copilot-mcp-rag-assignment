// A write that waits for a human decision. It shows the exact arguments the
// tool would be called with, and Approve and Reject. The buttons stay disabled
// until the run has finished, because the backend accepts a decision only for
// a stored run, and while a decision is on its way.

import { useId } from 'react';
import type { ApprovalDecision } from '../../api/types';
import { formatTimestamp } from '../../lib/format';
import type { ApprovalView } from '../../state/runState';
import { Badge } from '../common/Badge';
import { JsonView } from '../common/JsonView';
import { ServerTag } from '../common/ServerTag';
import { ApprovalOutcome } from './ApprovalOutcome';
import './ApprovalCard.css';

interface ApprovalCardProps {
  view: ApprovalView;
  /** True once `run_completed` has arrived for the run that raised the request. */
  runFinished: boolean;
  onDecide: (approvalId: string, decision: ApprovalDecision) => void;
}

function describeAvailability(view: ApprovalView, runFinished: boolean): string {
  if (!runFinished) {
    return 'You can decide once the run has finished.';
  }
  if (view.submitting) {
    return 'Sending your decision.';
  }
  const expiry = formatTimestamp(view.approval.expires_at);
  return `Nothing is written until you approve. The request expires at ${expiry}.`;
}

export function ApprovalCard({ view, runFinished, onDecide }: ApprovalCardProps) {
  const hintId = useId();
  const { approval } = view;
  const disabled = !runFinished || view.submitting;

  return (
    <section className="approval" aria-label={`Approval request: ${approval.summary}`}>
      <div className="approval__header">
        <Badge tone="attention" icon="lock">
          Write needs approval
        </Badge>
        <ServerTag server={approval.server} />
        <code>{approval.tool}</code>
      </div>
      <p className="approval__summary">{approval.summary}</p>
      <h4>Exact arguments of the write</h4>
      <JsonView value={approval.arguments} label={`Arguments of ${approval.tool}`} />

      {approval.status === 'pending' && (
        <div className="approval__decision">
          <div className="approval__buttons">
            <button
              type="button"
              className="button button--primary"
              disabled={disabled}
              aria-describedby={hintId}
              onClick={() => onDecide(approval.approval_id, 'approve')}
            >
              Approve
            </button>
            <button
              type="button"
              className="button"
              disabled={disabled}
              aria-describedby={hintId}
              onClick={() => onDecide(approval.approval_id, 'reject')}
            >
              Reject
            </button>
          </div>
          <p id={hintId} className="muted small">
            {describeAvailability(view, runFinished)}
          </p>
        </div>
      )}

      <div className="approval__result" aria-live="polite">
        {view.requestError !== null && (
          <p className="approval__request-error">
            The decision was not accepted: {view.requestError}
          </p>
        )}
        <ApprovalOutcome view={view} />
      </div>
    </section>
  );
}
