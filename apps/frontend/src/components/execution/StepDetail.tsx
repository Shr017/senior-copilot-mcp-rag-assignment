// Everything recorded about the selected step: why it exists, which server
// and tool handled it, the resolved arguments, the output or error, attempts,
// trace identifiers, and the schemas of the tool.

import type { ApprovalDecision, ServerDescriptor } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { formatDuration, formatTimestamp } from '../../lib/format';
import type { ApprovalView, StepView } from '../../state/runState';
import { ApprovalCard } from '../approval/ApprovalCard';
import { ErrorDetail } from '../common/ErrorDetail';
import { JsonView } from '../common/JsonView';
import { ServerTag } from '../common/ServerTag';
import { StatusBadge } from '../common/StatusBadge';
import { StepSchemas } from './StepSchemas';
import './StepDetail.css';

interface StepDetailProps {
  view: StepView;
  /** The approval request of the step, when it is a write. */
  approval: ApprovalView | null;
  runFinished: boolean;
  servers: Resource<ServerDescriptor[]>;
  onDecide: (approvalId: string, decision: ApprovalDecision) => void;
}

export function StepDetail({ view, approval, runFinished, servers, onDecide }: StepDetailProps) {
  const { step, retries } = view;
  return (
    <section className="step-detail" aria-label={`Step ${step.step_id}`}>
      <div className="step-detail__header">
        <h3>
          Step <code>{step.step_id}</code>
        </h3>
        <StatusBadge status={step.status} />
      </div>
      <p>{step.purpose}</p>

      <dl className="fields">
        <dt>Server</dt>
        <dd>
          <ServerTag server={step.server} />
        </dd>
        <dt>Tool</dt>
        <dd className="mono">{step.tool ?? 'document retrieval'}</dd>
        <dt>Depends on</dt>
        <dd className="mono">
          {step.depends_on.length === 0 ? 'nothing' : step.depends_on.join(', ')}
        </dd>
        <dt>Started</dt>
        <dd>{formatTimestamp(step.started_at)}</dd>
        <dt>Finished</dt>
        <dd>{formatTimestamp(step.finished_at)}</dd>
        <dt>Duration</dt>
        <dd>{formatDuration(step.duration_ms)}</dd>
        <dt>Attempts</dt>
        <dd>{step.attempts}</dd>
        <dt>Upstream attempts</dt>
        <dd>{step.upstream_attempts ?? 'not reported'}</dd>
        <dt>Upstream status</dt>
        <dd>{step.upstream_status ?? 'not reported'}</dd>
        <dt>Trace ID</dt>
        <dd className="mono">{step.trace_id ?? 'none'}</dd>
        <dt>Echoed by source system</dt>
        <dd className="mono">{step.upstream_trace_id ?? 'not reported'}</dd>
        <dt>Evidence ID</dt>
        <dd className="mono">{step.evidence_id ?? 'none'}</dd>
      </dl>

      {view.replayed && (
        <p className="muted small">Replayed from the stored run; the tool was not called again.</p>
      )}
      {step.skip_reason !== null && (
        <div className="step-detail__block">
          <h4>Skip reason</h4>
          <p>{step.skip_reason}</p>
        </div>
      )}
      {retries.length > 0 && (
        <div className="step-detail__block">
          <h4>Retries</h4>
          <ol className="step-detail__retries">
            {retries.map((retry) => (
              <li key={retry.attempt}>
                Attempt {retry.attempt} failed with <code>{retry.error.code}</code>:{' '}
                {retry.error.message} Retried after {formatDuration(retry.delayMs)}.
              </li>
            ))}
          </ol>
        </div>
      )}
      {step.error !== null && (
        <div className="step-detail__block">
          <h4>Error</h4>
          <ErrorDetail error={step.error} />
        </div>
      )}
      {approval !== null && (
        <ApprovalCard view={approval} runFinished={runFinished} onDecide={onDecide} />
      )}

      <div className="step-detail__block">
        <h4>Resolved arguments</h4>
        {step.arguments === null ? (
          <p className="muted small">No arguments were resolved.</p>
        ) : (
          <JsonView value={step.arguments} label={`Arguments of step ${step.step_id}`} />
        )}
      </div>
      <div className="step-detail__block">
        <h4>Output</h4>
        {step.output === null ? (
          <p className="muted small">The step produced no output.</p>
        ) : (
          <JsonView value={step.output} label={`Output of step ${step.step_id}`} />
        )}
      </div>
      <div className="step-detail__block">
        <h4>Tool schemas</h4>
        <StepSchemas step={step} servers={servers} />
      </div>
    </section>
  );
}
