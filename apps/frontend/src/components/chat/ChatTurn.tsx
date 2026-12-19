// One exchange: the user's request, then the copilot's reply or the reason
// there is none.

import type { ApprovalDecision } from '../../api/types';
import type { ApprovalView, RunView, Turn } from '../../state/runState';
import { StateNotice } from '../common/StateNotice';
import { RunMessage } from './RunMessage';

interface ChatTurnProps {
  turn: Turn;
  /** The run that answers the turn, once its first event has arrived. */
  run: RunView | null;
  approvals: Record<string, ApprovalView>;
  selected: boolean;
  busy: boolean;
  onCitationSelect: (runId: string, citationId: string) => void;
  onRunSelect: (runId: string) => void;
  onPromptSelect: (message: string) => void;
  onDecide: (approvalId: string, decision: ApprovalDecision) => void;
}

export function ChatTurn({ turn, run, ...runMessageProps }: ChatTurnProps) {
  return (
    <>
      <div className="turn__request">
        <span className="visually-hidden">You asked: </span>
        {turn.message}
      </div>
      <div className="turn__reply">
        <span className="visually-hidden">The copilot replied: </span>
        {run !== null && <RunMessage run={run} {...runMessageProps} />}
        {run === null && turn.streaming && (
          <StateNotice kind="loading" title="Contacting the copilot" />
        )}
        {turn.error !== null && (
          <StateNotice kind="error" title="The request did not complete">
            {turn.error}
          </StateNotice>
        )}
      </div>
    </>
  );
}
