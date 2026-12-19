// One line that says where a run stands, announced to assistive tools as it
// changes. Its lamp takes the colour of the state.

import { describeProgress } from '../../lib/progress';
import type { Tone } from '../../lib/stepStatus';
import type { RunView } from '../../state/runState';
import { Icon, type IconName } from '../icons/Icon';

interface RunProgressProps {
  run: RunView;
}

interface ProgressMark {
  icon: IconName;
  tone: Tone;
}

function progressMark(run: RunView): ProgressMark {
  if (run.failure !== null || run.status === 'failed') {
    return { icon: 'cross', tone: 'danger' };
  }
  if (!run.finished) {
    return { icon: 'spinner', tone: 'info' };
  }
  if (run.status === 'completed') {
    return { icon: 'check', tone: 'success' };
  }
  return { icon: 'info', tone: run.status === 'partial' ? 'warning' : 'attention' };
}

export function RunProgress({ run }: RunProgressProps) {
  const mark = progressMark(run);
  return (
    <p className={`run-progress tone-${mark.tone}`} aria-live="polite">
      <span className="run-progress__lamp">
        <Icon name={mark.icon} size={12} />
      </span>
      <span>{describeProgress(run)}</span>
      {run.replayed && (
        <span className="muted">Answered from the stored run; no tool was called again.</span>
      )}
    </p>
  );
}
