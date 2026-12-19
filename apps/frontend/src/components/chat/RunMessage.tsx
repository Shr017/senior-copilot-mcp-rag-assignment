// The copilot's side of one turn: live progress, then a clarification or the
// answer, and the approval requests the run raised.

import type { ApprovalDecision } from '../../api/types';
import { orderedSteps, type ApprovalView, type RunView } from '../../state/runState';
import { ApprovalCard } from '../approval/ApprovalCard';
import { AnswerView } from './AnswerView';
import { ClarificationCard } from './ClarificationCard';
import { RunProgress } from './RunProgress';

interface RunMessageProps {
  run: RunView;
  approvals: Record<string, ApprovalView>;
  /** True when the execution and evidence regions show this run. */
  selected: boolean;
  busy: boolean;
  onCitationSelect: (runId: string, citationId: string) => void;
  onRunSelect: (runId: string) => void;
  onPromptSelect: (message: string) => void;
  onDecide: (approvalId: string, decision: ApprovalDecision) => void;
}

function approvalsOf(run: RunView, approvals: Record<string, ApprovalView>): ApprovalView[] {
  const views: ApprovalView[] = [];
  for (const { step } of orderedSteps(run)) {
    const view = step.approval_id === null ? undefined : approvals[step.approval_id];
    if (view !== undefined) {
      views.push(view);
    }
  }
  return views;
}

export function RunMessage({
  run,
  approvals,
  selected,
  busy,
  onCitationSelect,
  onRunSelect,
  onPromptSelect,
  onDecide,
}: RunMessageProps) {
  return (
    <div className="run-message">
      <RunProgress run={run} />
      {run.clarification !== null && (
        <ClarificationCard
          clarification={run.clarification}
          disabled={busy}
          onPromptSelect={onPromptSelect}
        />
      )}
      {run.answer !== null && (
        <AnswerView
          answer={run.answer}
          evidence={run.evidence}
          onCitationSelect={(citationId) => onCitationSelect(run.runId, citationId)}
        />
      )}
      {approvalsOf(run, approvals).map((view) => (
        <ApprovalCard
          key={view.approval.approval_id}
          view={view}
          runFinished={run.finished}
          onDecide={onDecide}
        />
      ))}
      {run.plan !== null && (
        <div className="run-message__footer">
          <button
            type="button"
            className="button"
            aria-pressed={selected}
            onClick={() => onRunSelect(run.runId)}
          >
            {selected ? 'Shown in execution and evidence' : 'Show execution and evidence'}
          </button>
          <span className="muted small">
            Trace <code>{run.traceId}</code>
          </span>
        </div>
      )}
    </div>
  );
}
