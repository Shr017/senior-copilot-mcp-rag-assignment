// The identity and outcome of the run shown in the execution region.

import type { RunStatus } from '../../api/types';
import { formatDuration, formatTimestamp } from '../../lib/format';
import type { Tone } from '../../lib/stepStatus';
import type { RunView } from '../../state/runState';
import { Badge } from '../common/Badge';
import { Disclosure } from '../common/Disclosure';
import type { IconName } from '../icons/Icon';

interface RunStatusInfo {
  label: string;
  tone: Tone;
  icon: IconName;
}

const RUN_STATUS: Record<RunStatus, RunStatusInfo> = {
  completed: { label: 'Completed', tone: 'success', icon: 'check' },
  partial: { label: 'Completed with gaps', tone: 'warning', icon: 'alert' },
  clarification: { label: 'Needs clarification', tone: 'attention', icon: 'info' },
  failed: { label: 'Failed', tone: 'danger', icon: 'cross' },
};
const IN_PROGRESS: RunStatusInfo = { label: 'In progress', tone: 'info', icon: 'spinner' };

interface RunSummaryProps {
  run: RunView;
}

export function RunSummary({ run }: RunSummaryProps) {
  const status = run.status === null ? IN_PROGRESS : RUN_STATUS[run.status];
  return (
    <div className="run-summary">
      <p className="run-summary__request" title={run.message}>
        {run.message}
      </p>
      <p className="run-summary__facts">
        <Badge tone={status.tone} icon={status.icon}>
          {status.label}
        </Badge>
        <span>{run.durationMs === null ? 'still running' : formatDuration(run.durationMs)}</span>
        <span>{run.mode} mode</span>
        <span>
          Trace <code>{run.traceId}</code>
        </span>
      </p>
      {run.replayed && (
        <p className="muted small">
          These steps were replayed from the stored run that the request refers to. No tool was
          called again.
        </p>
      )}
      <Disclosure label="Run details">
        <dl className="fields">
          <dt>Started</dt>
          <dd>{formatTimestamp(run.startedAt)}</dd>
          <dt>Run ID</dt>
          <dd className="mono">{run.runId}</dd>
          <dt>Request ID</dt>
          <dd className="mono">{run.requestId}</dd>
          <dt>Conversation ID</dt>
          <dd className="mono">{run.conversationId}</dd>
        </dl>
      </Disclosure>
    </div>
  );
}
