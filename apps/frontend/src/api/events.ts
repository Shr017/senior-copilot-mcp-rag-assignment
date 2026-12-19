// Run events: the messages of the `/api/chat` event stream. One interface per
// event type describes its `data`, and `parseRunEvent` checks the envelope of a
// received message before the rest of the application sees it.

import { isRecord } from '../lib/guards';
import type {
  Answer,
  ApprovalRequest,
  Clarification,
  EvidenceBundle,
  JsonObject,
  Plan,
  RunFailure,
  RunMode,
  RunStatus,
  StepError,
  StepRun,
} from './types';

export interface RunStartedData {
  conversation_id: string;
  request_id: string;
  trace_id: string;
  message: string;
  mode: RunMode;
}

export interface PlanCreatedData {
  plan: Plan;
  replayed?: boolean;
}

export interface StepStartedData {
  step_id: string;
  attempt: number;
  arguments: JsonObject;
}

export interface StepRetryingData {
  step_id: string;
  attempt: number;
  error: StepError;
  delay_ms: number;
}

export interface StepFinishedData {
  step: StepRun;
  replayed?: boolean;
}

export interface ApprovalRequiredData {
  approval: ApprovalRequest;
  step: StepRun;
}

export interface EvidenceReadyData {
  evidence: EvidenceBundle;
}

export interface AnswerCompletedData {
  answer: Answer;
  steps: StepRun[];
}

export interface RunCompletedData {
  status: RunStatus;
  duration_ms: number;
}

export interface RunFailedData {
  error: RunFailure;
}

interface EventEnvelope<TType extends string, TData> {
  type: TType;
  run_id: string;
  sequence: number;
  timestamp: string;
  data: TData;
}

export type RunEvent =
  | EventEnvelope<'run_started', RunStartedData>
  | EventEnvelope<'plan_created', PlanCreatedData>
  | EventEnvelope<'clarification_requested', Clarification>
  | EventEnvelope<'step_started', StepStartedData>
  | EventEnvelope<'step_retrying', StepRetryingData>
  | EventEnvelope<'step_completed' | 'step_failed' | 'step_skipped', StepFinishedData>
  | EventEnvelope<'approval_required', ApprovalRequiredData>
  | EventEnvelope<'evidence_ready', EvidenceReadyData>
  | EventEnvelope<'answer_completed', AnswerCompletedData>
  | EventEnvelope<'run_completed', RunCompletedData>
  | EventEnvelope<'run_failed', RunFailedData>;

/**
 * Parse the `data` field of one stream message.
 *
 * Returns null when the text is not JSON or lacks the event envelope. The
 * payload inside `data` is trusted to match the backend models; an event type
 * this client does not know is passed on and ignored by the reducer.
 */
export function parseRunEvent(text: string): RunEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return null;
  }
  if (
    !isRecord(value) ||
    typeof value.type !== 'string' ||
    typeof value.run_id !== 'string' ||
    typeof value.sequence !== 'number' ||
    typeof value.timestamp !== 'string' ||
    !isRecord(value.data)
  ) {
    return null;
  }
  return value as unknown as RunEvent;
}
