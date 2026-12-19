import { describe, expect, it } from 'vitest';
import type { RunEvent } from '../api/events';
import type { RunRecord } from '../api/types';
import * as acceptance from '../test/fixtures/acceptanceRun';
import { CONVERSATION_ID, RUN_ID, TRACE_ID } from '../test/fixtures/builders';
import * as scenarios from '../test/fixtures/scenarios';
import { reduce, runAfter, stateAfter } from '../test/helpers';
import { runReducer } from './runReducer';
import { INITIAL_STATE, orderedSteps } from './runState';

describe('a full recorded run', () => {
  const state = stateAfter(acceptance.events);
  const run = runAfter(acceptance.events);

  it('links the run to the turn and keeps the conversation identifier', () => {
    expect(state.conversationId).toBe(CONVERSATION_ID);
    expect(state.turns).toEqual([
      { message: 'request', runId: RUN_ID, streaming: true, error: null },
    ]);
    expect(run).toMatchObject({
      traceId: TRACE_ID,
      message: acceptance.MESSAGE,
      mode: 'offline',
      finished: true,
      status: 'completed',
      durationMs: 1184.52,
      replayed: false,
    });
  });

  it('holds the plan, the evidence and the answer', () => {
    expect(run.plan).toEqual(acceptance.plan);
    expect(run.evidence).toEqual(acceptance.evidence);
    expect(run.answer).toEqual(acceptance.answer);
  });

  it('ends with the final record of every step, in plan order', () => {
    expect(orderedSteps(run).map((view) => view.step)).toEqual(acceptance.steps);
    expect(run.steps.summary?.step.evidence_id).toBe('T3');
    expect(run.steps.maintenance?.step.server).toBe('maintenance-workorders');
  });
});

describe('a run in progress', () => {
  it('starts every planned step as pending', () => {
    const run = runAfter(acceptance.events.slice(0, 2));

    expect(run.finished).toBe(false);
    expect(run.stepOrder).toEqual(acceptance.plan.steps.map((step) => step.id));
    expect(orderedSteps(run).every((view) => view.step.status === 'pending')).toBe(true);
    expect(run.steps.documents?.step).toMatchObject({ kind: 'retrieval', server: null });
  });

  it('marks a started step as running, from the time of the event', () => {
    const upToStart = acceptance.events.slice(0, 3);
    const run = runAfter(upToStart);

    expect(run.steps.asset?.step).toMatchObject({
      status: 'running',
      attempts: 1,
      arguments: { query: 'Boiler Feed Pump 101', limit: 5 },
      started_at: upToStart[2]?.timestamp,
    });
    expect(run.lastEventAt).toBe(upToStart[2]?.timestamp);
  });
});

describe('retries, failure and skip', () => {
  it('shows the attempt and the error while a step is being retried', () => {
    const run = runAfter(scenarios.failureEvents.slice(0, 5));

    expect(run.steps.latest?.step).toMatchObject({ status: 'retrying', attempts: 2 });
    expect(run.steps.latest?.retries).toEqual([
      { attempt: 1, error: scenarios.timeout, delayMs: 500 },
      { attempt: 2, error: scenarios.unavailable, delayMs: 1000 },
    ]);
  });

  it('records the failed step, keeps its retries, and skips its dependant', () => {
    const run = runAfter(scenarios.failureEvents);

    expect(run.steps.latest?.step).toEqual(scenarios.failedStep);
    expect(run.steps.latest?.retries).toHaveLength(2);
    expect(run.steps.recommendations?.step).toEqual(scenarios.skippedStep);
    expect(run.status).toBe('partial');
  });
});

describe('a run whose orchestration failed', () => {
  const run = runAfter(scenarios.crashEvents);

  it('keeps the reason and ends as failed', () => {
    expect(run.failure).toEqual(scenarios.crashFailure);
    expect(run).toMatchObject({ finished: true, status: 'failed', durationMs: 212.6 });
  });

  it('keeps the plan and the steps that had finished', () => {
    expect(run.plan).toEqual(acceptance.plan);
    expect(run.steps.asset?.step.status).toBe('completed');
    expect(run.steps.summary?.step.status).toBe('pending');
  });
});

describe('approval', () => {
  const awaiting = stateAfter(scenarios.approvalEvents);
  const finished = runReducer(awaiting, {
    type: 'event_received',
    event: scenarios.approvalRunCompleted,
  });

  it('records the request and leaves the step awaiting approval', () => {
    const run = awaiting.runs[scenarios.APPROVAL_RUN_ID];

    expect(run?.finished).toBe(false);
    expect(run?.steps.create?.step).toEqual(scenarios.awaitingStep);
    expect(awaiting.approvals[scenarios.APPROVAL_ID]).toEqual({
      approval: scenarios.approval,
      submitting: false,
      output: null,
      error: null,
      requestError: null,
    });
  });

  it('marks the run as finished when run_completed arrives', () => {
    expect(finished.runs[scenarios.APPROVAL_RUN_ID]?.finished).toBe(true);
  });

  it('marks a decision as in flight', () => {
    const state = runReducer(finished, {
      type: 'approval_submitted',
      approvalId: scenarios.APPROVAL_ID,
    });

    expect(state.approvals[scenarios.APPROVAL_ID]?.submitting).toBe(true);
  });

  it('records an executed write on the approval and on the step', () => {
    const state = reduce(
      [
        { type: 'approval_submitted', approvalId: scenarios.APPROVAL_ID },
        { type: 'approval_decided', outcome: scenarios.executedOutcome },
      ],
      finished,
    );

    expect(state.approvals[scenarios.APPROVAL_ID]).toMatchObject({
      approval: { status: 'executed' },
      submitting: false,
      output: { issue_number: 42 },
    });
    expect(state.runs[scenarios.APPROVAL_RUN_ID]?.steps.create?.step.status).toBe('completed');
  });

  it('no longer reports a write as waiting once it was carried out', () => {
    const before = finished.runs[scenarios.APPROVAL_RUN_ID]?.evidence;
    const state = runReducer(finished, {
      type: 'approval_decided',
      outcome: scenarios.executedOutcome,
    });
    const after = state.runs[scenarios.APPROVAL_RUN_ID]?.evidence;

    expect(before?.gaps).toHaveLength(1);
    expect(before?.awaiting_approval).toEqual(['issue-tracker.create_issue']);
    expect(after?.gaps).toEqual([]);
    expect(after?.awaiting_approval).toEqual([]);
  });

  it('replaces the gap of a rejected write and keeps the gaps when none are reported', () => {
    const rejected = runReducer(finished, {
      type: 'approval_decided',
      outcome: scenarios.rejectedOutcome,
    });
    const unknown = runReducer(finished, {
      type: 'approval_decided',
      outcome: { ...scenarios.executedOutcome, gaps: null },
    });

    expect(rejected.runs[scenarios.APPROVAL_RUN_ID]?.evidence?.gaps).toEqual([
      'issue-tracker.create_issue was rejected and not carried out.',
    ]);
    expect(unknown.runs[scenarios.APPROVAL_RUN_ID]?.evidence?.gaps).toEqual(
      finished.runs[scenarios.APPROVAL_RUN_ID]?.evidence?.gaps,
    );
  });

  it('records a rejection and a failed write', () => {
    const rejected = runReducer(finished, {
      type: 'approval_decided',
      outcome: scenarios.rejectedOutcome,
    });
    const failed = runReducer(finished, {
      type: 'approval_decided',
      outcome: scenarios.failedOutcome,
    });

    expect(rejected.runs[scenarios.APPROVAL_RUN_ID]?.steps.create?.step.status).toBe('rejected');
    expect(failed.approvals[scenarios.APPROVAL_ID]).toMatchObject({
      approval: { status: 'failed' },
      error: { code: 'APPROVAL_INVALID' },
    });
  });

  it('keeps the request pending when the decision could not be delivered in time', () => {
    const state = reduce(
      [
        { type: 'approval_submitted', approvalId: scenarios.APPROVAL_ID },
        {
          type: 'approval_request_failed',
          approvalId: scenarios.APPROVAL_ID,
          message: 'The copilot backend cannot be reached.',
          at: scenarios.approval.created_at,
          status: null,
        },
      ],
      finished,
    );

    expect(state.approvals[scenarios.APPROVAL_ID]).toMatchObject({
      approval: { status: 'pending' },
      submitting: false,
      requestError: 'The copilot backend cannot be reached.',
    });
  });

  it('marks the request as expired when the decision was refused after its expiry', () => {
    const state = runReducer(finished, {
      type: 'approval_request_failed',
      approvalId: scenarios.APPROVAL_ID,
      message: 'The approval cannot be decided: approval has expired; ask the copilot again.',
      at: scenarios.approval.expires_at,
      status: null,
    });

    expect(state.approvals[scenarios.APPROVAL_ID]?.approval.status).toBe('expired');
  });

  it('takes the state of a refused request from the backend when it names one', () => {
    const state = runReducer(finished, {
      type: 'approval_request_failed',
      approvalId: scenarios.APPROVAL_ID,
      message: 'The approval cannot be decided: approval is already executed.',
      at: scenarios.approval.created_at,
      status: 'executed',
    });

    expect(state.approvals[scenarios.APPROVAL_ID]).toMatchObject({
      approval: { status: 'executed' },
      submitting: false,
      requestError: 'The approval cannot be decided: approval is already executed.',
    });
  });

  it('ignores actions for an approval it does not know', () => {
    const action = { type: 'approval_submitted', approvalId: 'apr-unknown' } as const;

    expect(runReducer(finished, action)).toBe(finished);
  });
});

describe('clarification', () => {
  it('holds the question and its suggestions, without a plan', () => {
    const run = runAfter(scenarios.clarificationEvents);

    expect(run.plan).toBeNull();
    expect(run.status).toBe('clarification');
    expect(run.clarification).toEqual({
      question: 'Which pump do you mean?',
      suggestions: ['Investigate Boiler Feed Pump 101', 'Investigate Boiler Feed Pump 102'],
    });
  });
});

describe('a replayed run', () => {
  const run = runAfter(scenarios.recallEvents);

  it('is marked as replayed, down to every step', () => {
    expect(run.replayed).toBe(true);
    expect(run.plan?.planner).toBe('memory');
    expect(orderedSteps(run).every((view) => view.replayed)).toBe(true);
  });

  it('shows the steps and the evidence of the run it explains', () => {
    expect(orderedSteps(run).map((view) => view.step)).toEqual(acceptance.steps);
    expect(run.evidence).toEqual(acceptance.evidence);
    expect(run.answer).toEqual(scenarios.recallAnswer);
  });

  it('updates the replayed copy of a step when its approval is decided', () => {
    const original = reduce(
      [{ type: 'event_received', event: scenarios.approvalRunCompleted }],
      stateAfter(scenarios.approvalEvents),
    );
    const replay: RunEvent[] = [
      { ...scenarios.recallEvents[0], sequence: 1 } as RunEvent,
      {
        type: 'step_completed',
        run_id: scenarios.RECALL_RUN_ID,
        sequence: 2,
        timestamp: scenarios.approval.created_at,
        data: { step: scenarios.awaitingStep, replayed: true },
      },
    ];
    const state = runReducer(stateAfter(replay, original), {
      type: 'approval_decided',
      outcome: scenarios.rejectedOutcome,
    });

    expect(state.runs[scenarios.RECALL_RUN_ID]?.steps.create?.step.status).toBe('rejected');
    expect(state.runs[scenarios.APPROVAL_RUN_ID]?.steps.create?.step.status).toBe('rejected');
  });
});

describe('robustness', () => {
  const state = stateAfter(acceptance.events.slice(0, 4));
  const run = state.runs[RUN_ID];

  it('ignores an unknown event type without throwing', () => {
    const unknown = {
      type: 'tool_progress',
      run_id: RUN_ID,
      sequence: 99,
      timestamp: '2026-07-01T08:00:09.000Z',
      data: { percent: 50 },
    } as unknown as RunEvent;

    const next = runReducer(state, { type: 'event_received', event: unknown }).runs[RUN_ID];

    expect(next).toEqual({
      ...run,
      lastSequence: 99,
      lastEventAt: '2026-07-01T08:00:09.000Z',
    });
  });

  it('drops an event that was already applied', () => {
    const repeated = acceptance.events[2];
    if (repeated === undefined) {
      throw new Error('The fixture is too short');
    }

    const next = runReducer(state, { type: 'event_received', event: repeated });

    expect(next.runs[RUN_ID]).toBe(run);
  });

  it('ignores an event of a run that never started', () => {
    const stray = { ...acceptance.events[3], run_id: 'run-unknown' } as RunEvent;

    expect(runReducer(state, { type: 'event_received', event: stray })).toBe(state);
  });

  it('ignores a step event for a step that the plan does not contain', () => {
    const stray = {
      type: 'step_started',
      run_id: RUN_ID,
      sequence: 50,
      timestamp: '2026-07-01T08:00:05.000Z',
      data: { step_id: 'ghost', attempt: 1, arguments: {} },
    } as const;

    const next = runReducer(state, { type: 'event_received', event: stray }).runs[RUN_ID];

    expect(next?.steps).toBe(run?.steps);
  });

  it('adds a finished step that the plan did not list', () => {
    const next = runAfter([
      ...scenarios.clarificationEvents.slice(0, 1),
      {
        type: 'step_completed',
        run_id: scenarios.CLARIFICATION_RUN_ID,
        sequence: 2,
        timestamp: '2026-07-01T08:00:01.000Z',
        data: { step: scenarios.failedStep, replayed: true },
      },
    ]);

    expect(next.stepOrder).toEqual(['latest']);
    expect(next.steps.latest).toMatchObject({ replayed: true });
  });
});

describe('the conversation', () => {
  it('shows a submitted message before the first event arrives', () => {
    const state = runReducer(INITIAL_STATE, { type: 'message_submitted', message: 'hello' });

    expect(state.turns).toEqual([{ message: 'hello', runId: null, streaming: true, error: null }]);
  });

  it('records how the stream of a turn ended', () => {
    const state = stateAfter(acceptance.events);
    const closed = runReducer(state, { type: 'stream_closed', error: null });
    const failed = runReducer(state, { type: 'stream_closed', error: 'Connection lost.' });

    expect(closed.turns[0]).toMatchObject({ streaming: false, error: null });
    expect(failed.turns[0]).toMatchObject({ streaming: false, error: 'Connection lost.' });
    expect(runReducer(INITIAL_STATE, { type: 'stream_closed', error: null })).toEqual(
      INITIAL_STATE,
    );
  });

  it('adds a second run to the same conversation', () => {
    const first = runReducer(stateAfter(acceptance.events), { type: 'stream_closed', error: null });
    const state = stateAfter(scenarios.recallEvents, first);

    expect(state.conversationId).toBe(CONVERSATION_ID);
    expect(state.turns.map((turn) => turn.runId)).toEqual([RUN_ID, scenarios.RECALL_RUN_ID]);
  });

  it('starts over on reset', () => {
    const state = runReducer(stateAfter(acceptance.events), { type: 'conversation_reset' });

    expect(state).toEqual(INITIAL_STATE);
  });

  const record: RunRecord = {
    run_id: RUN_ID,
    conversation_id: CONVERSATION_ID,
    request_id: 'req-1',
    trace_id: TRACE_ID,
    message: acceptance.MESSAGE,
    mode: 'offline',
    status: 'completed',
    created_at: '2026-07-01T08:00:00.000Z',
    duration_ms: 1184.52,
    plan: acceptance.plan,
    steps: acceptance.steps,
    evidence: acceptance.evidence,
    answer: acceptance.answer,
    clarification: null,
    memory: null,
    error: null,
  };

  it('restores the runs of a stored conversation', () => {
    const state = runReducer(INITIAL_STATE, {
      type: 'conversation_restored',
      conversationId: CONVERSATION_ID,
      records: [record],
      approvals: [],
    });

    expect(state.conversationId).toBe(CONVERSATION_ID);
    expect(state.turns).toEqual([
      { message: acceptance.MESSAGE, runId: RUN_ID, streaming: false, error: null },
    ]);
    expect(state.runs[RUN_ID]).toMatchObject({
      finished: true,
      status: 'completed',
      answer: acceptance.answer,
      stepOrder: acceptance.plan.steps.map((step) => step.id),
    });
  });

  it('restores the approvals of the conversation, so a waiting write can still be decided', () => {
    const state = runReducer(INITIAL_STATE, {
      type: 'conversation_restored',
      conversationId: CONVERSATION_ID,
      records: [record],
      approvals: [scenarios.approval],
    });

    expect(state.approvals).toEqual({
      [scenarios.APPROVAL_ID]: {
        approval: scenarios.approval,
        submitting: false,
        output: null,
        error: null,
        requestError: null,
      },
    });
  });

  it('restores a failed run with its reason', () => {
    const failed: RunRecord = {
      ...record,
      status: 'failed',
      answer: null,
      error: scenarios.crashFailure,
    };

    const state = runReducer(INITIAL_STATE, {
      type: 'conversation_restored',
      conversationId: CONVERSATION_ID,
      records: [failed],
      approvals: [],
    });

    expect(state.runs[RUN_ID]).toMatchObject({
      status: 'failed',
      failure: scenarios.crashFailure,
    });
  });

  it('does not let a late restore replace a conversation that has begun', () => {
    const state = stateAfter(acceptance.events);

    const next = runReducer(state, {
      type: 'conversation_restored',
      conversationId: 'conv-other',
      records: [],
      approvals: [],
    });

    expect(next).toBe(state);
  });
});
