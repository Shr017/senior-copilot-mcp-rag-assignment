// The run as a timeline: one row per step, with a bar from the moment the
// step started to the moment it finished, on an axis shared by all steps.

import { stepElementId } from '../../lib/elementIds';
import { formatDuration } from '../../lib/format';
import { STEP_STATUS } from '../../lib/stepStatus';
import { describeStep } from '../../lib/stepSummary';
import { layoutTimeline } from '../../lib/timeline';
import type { StepView } from '../../state/runState';
import { ServerTag } from '../common/ServerTag';
import { StatusBadge } from '../common/StatusBadge';
import './ExecutionTimeline.css';

interface ExecutionTimelineProps {
  steps: StepView[];
  /** Time of the newest event of the run; running steps are drawn up to it. */
  lastEventAt: string;
  selectedStepId: string | null;
  onStepSelect: (stepId: string) => void;
}

export function ExecutionTimeline({
  steps,
  lastEventAt,
  selectedStepId,
  onStepSelect,
}: ExecutionTimelineProps) {
  const layout = layoutTimeline(
    steps.map((view) => view.step),
    lastEventAt,
  );
  return (
    <div className="timeline" role="group" aria-label="Execution timeline">
      <ol className="timeline__rows">
        {steps.map((view, index) => {
          const { step } = view;
          const bar = layout.rows[index]?.bar ?? null;
          return (
            <li key={step.step_id}>
              <button
                id={stepElementId(step.step_id)}
                type="button"
                className={`timeline__row tone-${STEP_STATUS[step.status].tone}`}
                aria-pressed={step.step_id === selectedStepId}
                onClick={() => onStepSelect(step.step_id)}
              >
                <span className="timeline__label">
                  <code className="timeline__tool">{step.tool ?? 'document retrieval'}</code>
                  <ServerTag server={step.server} />
                </span>
                <span className="timeline__state">
                  <StatusBadge status={step.status} />
                  <span className="muted">{describeStep(view)}</span>
                </span>
                <span className="timeline__track">
                  {bar !== null && (
                    <span
                      className="timeline__bar"
                      style={{ left: `${bar.offsetPercent}%`, width: `${bar.widthPercent}%` }}
                    />
                  )}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
      <p className="timeline__axis muted small">
        <span>0 ms</span>
        <span>{formatDuration(layout.totalMs)}</span>
      </p>
    </div>
  );
}
