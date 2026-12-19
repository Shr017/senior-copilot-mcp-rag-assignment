// What the planner decided: the goal as it understood it, the period it
// analyses, and the assumptions it made where the request left something open.

import type { Plan } from '../../api/types';
import { formatCount, formatTimestamp } from '../../lib/format';
import { Disclosure } from '../common/Disclosure';

interface PlanSummaryProps {
  plan: Plan;
}

export function PlanSummary({ plan }: PlanSummaryProps) {
  const label = `Plan: ${plan.intent}, ${formatCount(plan.steps.length, 'step')}, ${plan.planner} planner`;
  return (
    <Disclosure label={label}>
      <dl className="fields">
        <dt>Goal</dt>
        <dd>{plan.goal}</dd>
        <dt>Period</dt>
        <dd>
          {plan.time_range === null
            ? 'none'
            : `${formatTimestamp(plan.time_range.start_time)} to ${formatTimestamp(
                plan.time_range.end_time,
              )}`}
        </dd>
        <dt>Assumptions</dt>
        <dd>
          {plan.assumptions.length === 0 ? (
            'none'
          ) : (
            <ul className="plan__assumptions">
              {plan.assumptions.map((assumption, index) => (
                <li key={index}>{assumption}</li>
              ))}
            </ul>
          )}
        </dd>
      </dl>
    </Disclosure>
  );
}
