// One step in the execution graph: status, tool, server, timing and
// attempts. It is a button, so the graph can be walked with the keyboard.

import type { ReactNode } from 'react';
import { stepElementId } from '../../lib/elementIds';
import { STEP_STATUS } from '../../lib/stepStatus';
import { describeStep } from '../../lib/stepSummary';
import type { StepView } from '../../state/runState';
import { ServerTag } from '../common/ServerTag';
import { StatusBadge } from '../common/StatusBadge';

interface GraphNodeButtonProps {
  view: StepView;
  selected: boolean;
  onSelect: (stepId: string) => void;
}

/**
 * Offer the browser a line break after every underscore, so a long tool name
 * wraps between its words and not inside one. The text itself is unchanged.
 */
function breakAfterUnderscores(name: string): ReactNode[] {
  const words = name.split('_');
  return words.flatMap((word, index) =>
    index < words.length - 1 ? [`${word}_`, <wbr key={index} />] : [word],
  );
}

export function GraphNodeButton({ view, selected, onSelect }: GraphNodeButtonProps) {
  const { step } = view;
  return (
    <button
      id={stepElementId(step.step_id)}
      type="button"
      className={`graph-node tone-${STEP_STATUS[step.status].tone}`}
      aria-pressed={selected}
      onClick={() => onSelect(step.step_id)}
    >
      <span className="graph-node__top">
        <StatusBadge status={step.status} />
        <code className="graph-node__id" title={step.step_id}>
          {step.step_id}
        </code>
      </span>
      <span className="graph-node__tool mono" title={step.tool ?? undefined}>
        {step.tool === null ? 'document retrieval' : breakAfterUnderscores(step.tool)}
      </span>
      <ServerTag server={step.server} />
      <span className="graph-node__summary">{describeStep(view)}</span>
    </button>
  );
}
