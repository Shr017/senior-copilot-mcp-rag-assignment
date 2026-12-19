// The live status line of a run. It is a polite live region, so assistive
// tools announce each change without interrupting.

import { describeProgress } from '../../lib/progress';
import type { RunView } from '../../state/runState';
import { Icon, type IconName } from '../icons/Icon';

interface RunProgressProps {
  run: RunView;
}

function progressIcon(run: RunView): IconName {
  if (run.failure !== null || run.status === 'failed') {
    return 'cross';
  }
  if (!run.finished) {
    return 'spinner';
  }
  return run.status === 'completed' ? 'check' : 'info';
}

export function RunProgress({ run }: RunProgressProps) {
  return (
    <p className="run-progress" aria-live="polite">
      <Icon name={progressIcon(run)} />
      <span>{describeProgress(run)}</span>
      {run.replayed && (
        <span className="muted">Answered from the stored run; no tool was called again.</span>
      )}
    </p>
  );
}
