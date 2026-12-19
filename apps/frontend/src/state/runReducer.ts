// The reducer of the application state. It is pure: given the same state and
// action it returns the same result, and it never reads a clock or the network.
// Components and hooks only dispatch actions and render what it returns.

import type { RunEvent } from '../api/events';
import type { ApprovalOutcome, ApprovalRequest, ApprovalStatus, RunRecord } from '../api/types';
import { foldEvent } from './runEvents';
import {
  INITIAL_STATE,
  newApprovalView,
  runFromRecord,
  type ApprovalView,
  type CopilotState,
  type RunView,
  type Turn,
} from './runState';

export type CopilotAction =
  | { type: 'message_submitted'; message: string }
  | { type: 'event_received'; event: RunEvent }
  | { type: 'stream_closed'; error: string | null }
  | { type: 'approval_submitted'; approvalId: string }
  | { type: 'approval_decided'; outcome: ApprovalOutcome }
  | {
      type: 'approval_request_failed';
      approvalId: string;
      message: string;
      at: string;
      /** The state the backend reported for the request, when it refused the decision. */
      status: ApprovalStatus | null;
    }
  | {
      type: 'conversation_restored';
      conversationId: string;
      records: RunRecord[];
      approvals: ApprovalRequest[];
    }
  | { type: 'conversation_reset' };

function changeLastTurn(turns: Turn[], change: (turn: Turn) => Turn): Turn[] {
  const last = turns.at(-1);
  if (last === undefined) {
    return turns;
  }
  return [...turns.slice(0, -1), change(last)];
}

function startRun(
  state: CopilotState,
  event: Extract<RunEvent, { type: 'run_started' }>,
): CopilotState {
  if (state.runs[event.run_id] !== undefined) {
    return state;
  }
  const run: RunView = {
    runId: event.run_id,
    conversationId: event.data.conversation_id,
    requestId: event.data.request_id,
    traceId: event.data.trace_id,
    message: event.data.message,
    mode: event.data.mode,
    startedAt: event.timestamp,
    lastEventAt: event.timestamp,
    lastSequence: event.sequence,
    finished: false,
    status: null,
    durationMs: null,
    plan: null,
    replayed: false,
    stepOrder: [],
    steps: {},
    evidence: null,
    answer: null,
    clarification: null,
    failure: null,
  };
  return {
    ...state,
    conversationId: event.data.conversation_id,
    turns: changeLastTurn(state.turns, (turn) =>
      turn.runId === null ? { ...turn, runId: event.run_id } : turn,
    ),
    runs: { ...state.runs, [run.runId]: run },
  };
}

function receiveEvent(state: CopilotState, event: RunEvent): CopilotState {
  if (event.type === 'run_started') {
    return startRun(state, event);
  }
  const run = state.runs[event.run_id];
  if (run === undefined) {
    return state;
  }
  const runs = { ...state.runs, [run.runId]: foldEvent(run, event) };
  if (event.type !== 'approval_required') {
    return { ...state, runs };
  }
  const { approval } = event.data;
  return {
    ...state,
    runs,
    approvals: { ...state.approvals, [approval.approval_id]: newApprovalView(approval) },
  };
}

function changeApproval(
  state: CopilotState,
  approvalId: string,
  change: (view: ApprovalView) => ApprovalView,
): CopilotState {
  const view = state.approvals[approvalId];
  if (view === undefined) {
    return state;
  }
  return { ...state, approvals: { ...state.approvals, [approvalId]: change(view) } };
}

/** Return the list without the first occurrence of the item. */
function withoutOne(items: string[], item: string): string[] {
  const position = items.indexOf(item);
  return position < 0 ? items : [...items.slice(0, position), ...items.slice(position + 1)];
}

/**
 * Record the outcome of a decision. The step is updated in every run that
 * shows it, because a recalled run repeats the steps of the run it explains.
 * The gaps of the run that asked for the approval are replaced by those the
 * server reports, so a write that was carried out is no longer shown as
 * waiting.
 */
function recordDecision(state: CopilotState, outcome: ApprovalOutcome): CopilotState {
  const { approval, step, output, error, gaps } = outcome;
  const next = changeApproval(state, approval.approval_id, () => ({
    approval,
    submitting: false,
    output,
    error,
    requestError: null,
  }));
  const runs: Record<string, RunView> = {};
  for (const [runId, run] of Object.entries(next.runs)) {
    const view = step === null ? undefined : run.steps[step.step_id];
    const decided =
      step !== null && view !== undefined && view.step.approval_id === approval.approval_id
        ? { ...run, steps: { ...run.steps, [step.step_id]: { ...view, step } } }
        : run;
    runs[runId] =
      runId === approval.run_id && gaps !== null && decided.evidence !== null
        ? {
            ...decided,
            evidence: {
              ...decided.evidence,
              gaps,
              awaiting_approval: withoutOne(
                decided.evidence.awaiting_approval,
                `${approval.server}.${approval.tool}`,
              ),
            },
          }
        : decided;
  }
  return { ...next, runs };
}

function restoreConversation(
  conversationId: string,
  records: RunRecord[],
  approvals: ApprovalRequest[],
): CopilotState {
  const runs = records.map(runFromRecord);
  return {
    conversationId,
    turns: runs.map((run) => ({
      message: run.message,
      runId: run.runId,
      streaming: false,
      error: null,
    })),
    runs: Object.fromEntries(runs.map((run) => [run.runId, run])),
    approvals: Object.fromEntries(
      approvals.map((approval) => [approval.approval_id, newApprovalView(approval)]),
    ),
  };
}

export function runReducer(state: CopilotState, action: CopilotAction): CopilotState {
  switch (action.type) {
    case 'message_submitted':
      return {
        ...state,
        turns: [
          ...state.turns,
          { message: action.message, runId: null, streaming: true, error: null },
        ],
      };
    case 'event_received':
      return receiveEvent(state, action.event);
    case 'stream_closed':
      return {
        ...state,
        turns: changeLastTurn(state.turns, (turn) => ({
          ...turn,
          streaming: false,
          error: action.error,
        })),
      };
    case 'approval_submitted':
      return changeApproval(state, action.approvalId, (view) => ({
        ...view,
        submitting: true,
        requestError: null,
      }));
    case 'approval_decided':
      return recordDecision(state, action.outcome);
    case 'approval_request_failed':
      return changeApproval(state, action.approvalId, (view) => {
        // The backend's word on the state of the request is used when it gave
        // one. Without it, a request past its deadline can only have expired.
        const expired = Date.parse(action.at) >= Date.parse(view.approval.expires_at);
        const status = action.status ?? (expired ? 'expired' : view.approval.status);
        return {
          ...view,
          approval: { ...view.approval, status },
          submitting: false,
          requestError: action.message,
        };
      });
    case 'conversation_restored':
      // A message sent while the stored conversation was loading takes precedence.
      return state.turns.length === 0
        ? restoreConversation(action.conversationId, action.records, action.approvals)
        : state;
    case 'conversation_reset':
      return INITIAL_STATE;
  }
}
