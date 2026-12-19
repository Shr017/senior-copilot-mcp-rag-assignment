// The status of a step as a badge: icon, label and colour together.

import type { StepStatus } from '../../api/types';
import { STEP_STATUS } from '../../lib/stepStatus';
import { Badge } from './Badge';

interface StatusBadgeProps {
  status: StepStatus;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const info = STEP_STATUS[status];
  return (
    <Badge tone={info.tone} icon={info.icon}>
      {info.label}
    </Badge>
  );
}
