// The execution region: the selected run as a graph or a timeline, and the
// detail of the step selected in it.

import { useState } from 'react';
import type { ApprovalDecision, ServerDescriptor } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { orderedSteps, type ApprovalView, type RunView } from '../../state/runState';
import { StateNotice } from '../common/StateNotice';
import { Icon } from '../icons/Icon';
import { EmptyGraph } from './EmptyGraph';
import { ExecutionGraph } from './ExecutionGraph';
import { ExecutionTimeline } from './ExecutionTimeline';
import { PlanSummary } from './PlanSummary';
import { RunSummary } from './RunSummary';
import { StepDetail } from './StepDetail';
import './ExecutionPanel.css';

type ViewMode = 'graph' | 'timeline';

interface ExecutionPanelProps {
  run: RunView | null;
  approvals: Record<string, ApprovalView>;
  servers: Resource<ServerDescriptor[]>;
  selectedStepId: string | null;
  onStepSelect: (stepId: string) => void;
  onDecide: (approvalId: string, decision: ApprovalDecision) => void;
}

function describeNoSteps(run: RunView): { kind: 'loading' | 'empty'; title: string } {
  if (run.clarification !== null) {
    return { kind: 'empty', title: 'Nothing was executed: the copilot asked for clarification.' };
  }
  if (run.plan === null && !run.finished) {
    return { kind: 'loading', title: 'Planning the request' };
  }
  return { kind: 'empty', title: 'This run has no steps.' };
}

export function ExecutionPanel({
  run,
  approvals,
  servers,
  selectedStepId,
  onStepSelect,
  onDecide,
}: ExecutionPanelProps) {
  const [mode, setMode] = useState<ViewMode>('graph');

  if (run === null) {
    return (
      <div className="execution">
        <h2>Execution</h2>
        <EmptyGraph />
        <StateNotice kind="empty" title="No run yet">
          Send a request to see its plan, the MCP server and tool behind every step, and the trace.
        </StateNotice>
      </div>
    );
  }

  const steps = orderedSteps(run);
  const selected = selectedStepId === null ? null : (run.steps[selectedStepId] ?? null);
  const approvalId = selected?.step.approval_id ?? null;
  const noSteps = describeNoSteps(run);

  return (
    <div className="execution">
      <div className="execution__header">
        <h2>Execution</h2>
        <div className="execution__modes" role="group" aria-label="Execution view">
          <button
            type="button"
            className="button"
            aria-pressed={mode === 'graph'}
            onClick={() => setMode('graph')}
          >
            <Icon name="graph" />
            Graph
          </button>
          <button
            type="button"
            className="button"
            aria-pressed={mode === 'timeline'}
            onClick={() => setMode('timeline')}
          >
            <Icon name="timeline" />
            Timeline
          </button>
        </div>
      </div>
      <RunSummary run={run} />
      {run.plan !== null && <PlanSummary plan={run.plan} />}

      {run.failure !== null && (
        <StateNotice kind="error" title="The run failed">
          {run.failure.message}
        </StateNotice>
      )}
      {run.failure === null && steps.length === 0 && (
        <StateNotice kind={noSteps.kind} title={noSteps.title} />
      )}
      {steps.length > 0 && mode === 'graph' && (
        <ExecutionGraph steps={steps} selectedStepId={selectedStepId} onStepSelect={onStepSelect} />
      )}
      {steps.length > 0 && mode === 'timeline' && (
        <ExecutionTimeline
          steps={steps}
          lastEventAt={run.lastEventAt}
          selectedStepId={selectedStepId}
          onStepSelect={onStepSelect}
        />
      )}

      {selected !== null && (
        <StepDetail
          view={selected}
          approval={approvalId === null ? null : (approvals[approvalId] ?? null)}
          runFinished={run.finished}
          servers={servers}
          onDecide={onDecide}
        />
      )}
      {selected === null && steps.length > 0 && (
        <p className="muted small">
          Select a step to inspect its arguments, output, trace and tool schemas.
        </p>
      )}
    </div>
  );
}
