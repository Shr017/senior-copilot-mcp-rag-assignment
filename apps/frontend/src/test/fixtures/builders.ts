// Builders shared by the fixtures: plan steps, step records and run events
// with every field of the backend models present.

import type { RunEvent } from '../../api/events';
import type { JsonObject, PlanStep, StepRun } from '../../api/types';
import { pendingStep } from '../../state/runState';

export const RUN_ID = 'run-7f3c2a9d41e84b0f9a6d5c1e2b3a4f50';
export const CONVERSATION_ID = 'conv-0c1d2e3f4a5b4c6d8e9f0a1b2c3d4e5f';
export const TRACE_ID = '4bf92f3577b34da6a3ce929d0e0e4736';
export const REQUEST_ID = 'req-5d2f8c1a';

const RUN_START_MS = Date.parse('2026-07-01T08:00:00.000Z');

/** Return the timestamp `offsetMs` after the start of the fixture run. */
export function at(offsetMs: number): string {
  return new Date(RUN_START_MS + offsetMs).toISOString();
}

export function toolStep(
  id: string,
  server: string,
  tool: string,
  purpose: string,
  args: JsonObject,
  dependsOn: string[] = [],
): PlanStep {
  return {
    id,
    kind: 'tool',
    purpose,
    server,
    tool,
    arguments: args,
    for_each: null,
    max_items: null,
    query: null,
    fallback_query: null,
    filters: {},
    top_k: null,
    depends_on: dependsOn,
    unavailable_reason: null,
  };
}

export function retrievalStep(
  id: string,
  purpose: string,
  query: string,
  dependsOn: string[] = [],
): PlanStep {
  return {
    id,
    kind: 'retrieval',
    purpose,
    server: null,
    tool: null,
    arguments: {},
    for_each: null,
    max_items: null,
    query,
    fallback_query: null,
    filters: {},
    top_k: 6,
    depends_on: dependsOn,
    unavailable_reason: null,
  };
}

/** Return the record of a step that completed between two offsets of the run. */
export function completedStep(
  step: PlanStep,
  startMs: number,
  endMs: number,
  fields: Partial<StepRun>,
): StepRun {
  return {
    ...pendingStep(step),
    status: 'completed',
    attempts: 1,
    upstream_attempts: step.kind === 'tool' ? 1 : null,
    upstream_status: step.kind === 'tool' ? 200 : null,
    upstream_trace_id: step.kind === 'tool' ? TRACE_ID : null,
    started_at: at(startMs),
    finished_at: at(endMs),
    duration_ms: endMs - startMs,
    trace_id: TRACE_ID,
    ...fields,
  };
}

type BodyOf<TEvent> = TEvent extends RunEvent ? Pick<TEvent, 'type' | 'data'> : never;

/** A run event without the envelope fields that `sequence` fills in. */
export type EventBody = BodyOf<RunEvent>;

/**
 * Number a list of events and stamp them 50 ms apart, as the backend's
 * publisher does with the events of one run.
 */
export function sequence(events: EventBody[], runId: string = RUN_ID): RunEvent[] {
  return events.map((event, index) => ({
    ...event,
    run_id: runId,
    sequence: index + 1,
    timestamp: at(index * 50),
  }));
}
