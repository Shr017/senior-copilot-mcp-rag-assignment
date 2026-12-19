// What became of a write after the decision: executed with its result,
// rejected, failed with the error, expired without a decision, or sent without
// a recorded result.

import { formatTimestamp } from '../../lib/format';
import type { ApprovalView } from '../../state/runState';
import { Badge } from '../common/Badge';
import { ErrorDetail } from '../common/ErrorDetail';
import { JsonView } from '../common/JsonView';

interface ApprovalOutcomeProps {
  view: ApprovalView;
}

export function ApprovalOutcome({ view }: ApprovalOutcomeProps) {
  const { approval, output, error } = view;
  switch (approval.status) {
    case 'pending':
      return null;
    case 'executing':
      return (
        <div className="approval__outcome">
          <p>
            <Badge tone="attention" icon="clock">
              Result unknown
            </Badge>{' '}
            The write was approved and sent, but its result was not recorded. It is not sent again.
            Check {approval.server} before asking the copilot to repeat it.
          </p>
        </div>
      );
    case 'executed':
      return (
        <div className="approval__outcome">
          <p>
            <Badge tone="success" icon="check">
              Executed
            </Badge>{' '}
            The write was carried out at {formatTimestamp(approval.decided_at)}.
          </p>
          {output !== null && <JsonView value={output} label="Result of the write" />}
        </div>
      );
    case 'rejected':
      return (
        <div className="approval__outcome">
          <p>
            <Badge tone="critical" icon="ban">
              Rejected
            </Badge>{' '}
            Nothing was written.
          </p>
        </div>
      );
    case 'failed':
      return (
        <div className="approval__outcome">
          <p>
            <Badge tone="danger" icon="cross">
              Failed
            </Badge>{' '}
            The write was approved but did not succeed.
          </p>
          {error !== null && <ErrorDetail error={error} />}
        </div>
      );
    case 'expired':
      return (
        <div className="approval__outcome">
          <p>
            <Badge tone="muted" icon="clock">
              Expired
            </Badge>{' '}
            The request expired before a decision was made. Ask the copilot again to repeat it.
          </p>
        </div>
      );
  }
}
