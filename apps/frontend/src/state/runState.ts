// The view model of the application: what the interface knows about the
// conversation, its runs and the approvals raised by them. Wire types keep the
// backend's snake_case; fields that exist only in the interface are camelCase.

import type {
  Answer,
  ApprovalRequest,
  Clarification,
  EvidenceBundle,
  Plan,
  PlanStep,
  RunFailure,
  RunRecord,
  RunStatus,
  StepError,
  StepRun,
} from '../api/types';

/** One failed attempt that the registry is about to repeat. */
export interface RetryNotice {
  attempt: number;
  error: StepError;
  delayMs: number;
}

export interface StepView {
  step: StepRun;
  retries: RetryNotice[];
  /** True when the record was copied from an earlier run, not executed in this one. */
  replayed: boolean;
}

export interface RunView {
  runId: string;
  conversationId: string;
  requestId: string;
  traceId: string;
  message: string;
  mode: string;
  startedAt: string;
  lastEventAt: string;
  lastSequence: number;
  /** True once `run_completed` has arrived, which is when the backend has stored the run. */
  finished: boolean;
  status: RunStatus | null;
  durationMs: number | null;
  plan: Plan | null;
  replayed: boolean;
  stepOrder: string[];
  steps: Record<string, StepView>;
  evidence: EvidenceBundle | null;
  answer: Answer | null;
  clarification: Clarification | null;
  failure: RunFailure | null;
}

export interface ApprovalView {
  approval: ApprovalRequest;
  submitting: boolean;
  /** Result of the write, once it was executed. */
  output: unknown;
  /** Why the approved write failed. */
  error: StepError | null;
  /** Why the decision itself could not be delivered or was refused. */
  requestError: string | null;
}

/** One exchange in the chat: the user's message and the run that answers it. */
export interface Turn {
  message: string;
  runId: string | null;
  streaming: boolean;
  error: string | null;
}

export interface CopilotState {
  conversationId: string | null;
  turns: Turn[];
  runs: Record<string, RunView>;
  approvals: Record<string, ApprovalView>;
}

export const INITIAL_STATE: CopilotState = {
  conversationId: null,
  turns: [],
  runs: {},
  approvals: {},
};

export function pendingStep(step: PlanStep): StepRun {
  return {
    step_id: step.id,
    kind: step.kind,
    purpose: step.purpose,
    server: step.server,
    tool: step.tool,
    depends_on: step.depends_on,
    status: 'pending',
    arguments: null,
    output: null,
    error: null,
    attempts: 0,
    upstream_attempts: null,
    upstream_status: null,
    upstream_trace_id: null,
    started_at: null,
    finished_at: null,
    duration_ms: null,
    trace_id: null,
    evidence_id: null,
    skip_reason: null,
    approval_id: null,
  };
}

export function newStepView(step: StepRun, replayed = false): StepView {
  return { step, retries: [], replayed };
}

export function newApprovalView(approval: ApprovalRequest): ApprovalView {
  return { approval, submitting: false, output: null, error: null, requestError: null };
}

/** Build the view of a run that was stored by the backend in an earlier session. */
export function runFromRecord(record: RunRecord): RunView {
  return {
    runId: record.run_id,
    conversationId: record.conversation_id,
    requestId: record.request_id,
    traceId: record.trace_id,
    message: record.message,
    mode: record.mode,
    startedAt: record.created_at,
    lastEventAt: record.created_at,
    lastSequence: 0,
    finished: true,
    status: record.status,
    durationMs: record.duration_ms,
    plan: record.plan,
    replayed: false,
    stepOrder: record.steps.map((step) => step.step_id),
    steps: Object.fromEntries(record.steps.map((step) => [step.step_id, newStepView(step)])),
    evidence: record.evidence,
    answer: record.answer,
    clarification: record.clarification,
    failure: record.error,
  };
}

/** Return the steps of a run in plan order. */
export function orderedSteps(run: RunView): StepView[] {
  const views: StepView[] = [];
  for (const stepId of run.stepOrder) {
    const view = run.steps[stepId];
    if (view !== undefined) {
      views.push(view);
    }
  }
  return views;
}
