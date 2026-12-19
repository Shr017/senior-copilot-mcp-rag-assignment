// Shorter runs that exercise the states the acceptance scenario does not: a
// step that is retried and fails with its dependant skipped, a run whose
// orchestration failed, a write that waits for approval, a clarification, and
// a run replayed from the store.

import type { RunEvent } from '../../api/events';
import type {
  Answer,
  ApprovalOutcome,
  ApprovalRequest,
  EvidenceBundle,
  Plan,
  RunFailure,
  StepError,
  StepRun,
} from '../../api/types';
import { pendingStep } from '../../state/runState';
import * as acceptance from './acceptanceRun';
import {
  at,
  completedStep,
  CONVERSATION_ID,
  REQUEST_ID,
  sequence,
  toolStep,
  TRACE_ID,
  type EventBody,
} from './builders';

const ALARM = 'alarm-management';
const ISSUES = 'issue-tracker';

function runStarted(message: string): EventBody {
  return {
    type: 'run_started',
    data: {
      conversation_id: CONVERSATION_ID,
      request_id: REQUEST_ID,
      trace_id: TRACE_ID,
      message,
      mode: 'offline',
    },
  };
}

function emptyAnswer(summary: string, fields: Partial<Answer> = {}): Answer {
  return {
    summary: { text: summary, citations: [], supported: true },
    findings: [],
    contributing_factors: [],
    recommended_actions: [],
    evidence_influence: [],
    conflicts: [],
    gaps: [],
    confidence: 'low',
    confidence_reason: 'Part of the evidence is missing.',
    drafts: [],
    synthesizer: 'template',
    ...fields,
  };
}

function emptyEvidence(fields: Partial<EvidenceBundle> = {}): EvidenceBundle {
  return {
    tools: [],
    documents: [],
    quarantined: [],
    conflicts: [],
    gaps: [],
    awaiting_approval: [],
    retrieval_confidence: null,
    retrieval_query: null,
    ...fields,
  };
}

// --- A retried step that fails, and the step that needed its result ----------

const FAILURE_RUN_ID = 'run-failure';

const latest = toolStep('latest', ALARM, 'get_alarms', 'Find the most recent alarm', {
  page_size: 1,
});
const recommendations = toolStep(
  'recommendations',
  ALARM,
  'get_operator_recommendations',
  'Read the recommended operator actions',
  { alarm_id: '{{latest: alarms[0].alarm_id}}' },
  ['latest'],
);

export const timeout: StepError = {
  code: 'UPSTREAM_TIMEOUT',
  message: 'The alarm API did not answer within 5 seconds.',
  retryable: true,
  upstream_status: null,
  details: null,
};

export const unavailable: StepError = {
  code: 'UPSTREAM_UNAVAILABLE',
  message: 'The alarm API answered 503 Service Unavailable.',
  retryable: true,
  upstream_status: 503,
  details: null,
};

export const failedStep: StepRun = {
  ...pendingStep(latest),
  status: 'failed',
  arguments: { page_size: 1 },
  error: unavailable,
  attempts: 3,
  upstream_attempts: 3,
  upstream_status: 503,
  started_at: at(100),
  finished_at: at(3600),
  duration_ms: 3500,
  trace_id: TRACE_ID,
};

export const skippedStep: StepRun = {
  ...pendingStep(recommendations),
  status: 'skipped',
  skip_reason: 'Step latest (get_alarms) ended as failed, and this step needs its result.',
};

const failurePlan: Plan = {
  intent: 'investigate_asset_alarms',
  goal: 'Find the latest alarm and what to do about it.',
  planner: 'rule-based',
  steps: [latest, recommendations],
  assumptions: [],
  time_range: null,
};

export const failureEvents: RunEvent[] = sequence(
  [
    runStarted('What should the operator do about the latest alarm?'),
    { type: 'plan_created', data: { plan: failurePlan } },
    { type: 'step_started', data: { step_id: 'latest', attempt: 1, arguments: { page_size: 1 } } },
    {
      type: 'step_retrying',
      data: { step_id: 'latest', attempt: 1, error: timeout, delay_ms: 500 },
    },
    {
      type: 'step_retrying',
      data: { step_id: 'latest', attempt: 2, error: unavailable, delay_ms: 1000 },
    },
    { type: 'step_failed', data: { step: failedStep } },
    { type: 'step_skipped', data: { step: skippedStep } },
    {
      type: 'evidence_ready',
      data: { evidence: emptyEvidence({ gaps: ['alarm-management.get_alarms failed.'] }) },
    },
    {
      type: 'answer_completed',
      data: {
        answer: emptyAnswer('No evidence could be gathered for this request.', {
          gaps: ['alarm-management.get_alarms failed.'],
        }),
        steps: [failedStep, skippedStep],
      },
    },
    { type: 'run_completed', data: { status: 'partial', duration_ms: 3720 } },
  ],
  FAILURE_RUN_ID,
);

// --- A run whose orchestration failed after its first step -------------------

export const CRASH_RUN_ID = 'run-crash';

export const crashFailure: RunFailure = {
  code: 'INTERNAL',
  message: `The run failed unexpectedly (RuntimeError). Trace ${TRACE_ID} identifies it in the logs.`,
};

/** The acceptance run up to its first finished step, then the failure. */
export const crashEvents: RunEvent[] = sequence(
  [
    ...acceptance.events.slice(0, 4),
    { type: 'run_failed', data: { error: crashFailure } },
    { type: 'run_completed', data: { status: 'failed', duration_ms: 212.6 } },
  ],
  CRASH_RUN_ID,
);

// --- A write that waits for approval ----------------------------------------

export const APPROVAL_RUN_ID = 'run-approval';
export const APPROVAL_ID = 'apr-2b7e1f0c9d8a4e6fb5c3a1d0e9f8b7c6';

const issueArguments = {
  title: 'Recurring high alarms on Boiler Feed Pump 101',
  body: '## Summary\n\nBFP-101 raised 47 high alarms in 90 days.',
  labels: ['alarm-management', 'pump'],
};

const draft = toolStep('issue', ISSUES, 'draft_issue', 'Draft a GitHub issue', {
  title: issueArguments.title,
});
const create = toolStep(
  'create',
  ISSUES,
  'create_issue',
  'File the GitHub issue',
  { title: '{{issue: title}}', body: '{{issue: body}}', labels: '{{issue: labels}}' },
  ['issue'],
);

const draftedStep = completedStep(draft, 100, 180, {
  arguments: { title: issueArguments.title },
  output: issueArguments,
  evidence_id: 'T1',
});

export const awaitingStep: StepRun = {
  ...pendingStep(create),
  status: 'awaiting_approval',
  arguments: issueArguments,
  started_at: at(200),
  finished_at: at(205),
  duration_ms: 5,
  trace_id: TRACE_ID,
  approval_id: APPROVAL_ID,
};

export const approval: ApprovalRequest = {
  approval_id: APPROVAL_ID,
  run_id: APPROVAL_RUN_ID,
  conversation_id: CONVERSATION_ID,
  step_id: 'create',
  server: ISSUES,
  tool: 'create_issue',
  arguments: issueArguments,
  summary: `issue-tracker.create_issue: ${issueArguments.title}`,
  status: 'pending',
  created_at: at(200),
  expires_at: at(900_000),
  decided_at: null,
};

const approvalPlan: Plan = {
  intent: 'file_issue',
  goal: 'File a GitHub issue for the recurring alarms.',
  planner: 'rule-based',
  steps: [draft, create],
  assumptions: [],
  time_range: null,
};

export const draftAnswer: Answer = emptyAnswer(
  'A GitHub issue is drafted and waits for approval.',
  {
    gaps: ['issue-tracker.create_issue changes data and is waiting for your approval.'],
    confidence: 'medium',
    drafts: [
      {
        kind: 'github_issue',
        title: issueArguments.title,
        body: `${issueArguments.body}\n\n<img src=x onerror="alert(1)">`,
        step_id: 'issue',
        labels: issueArguments.labels,
      },
    ],
  },
);

/** The events up to the answer; `approvalRunCompleted` ends the run. */
export const approvalEvents: RunEvent[] = sequence(
  [
    runStarted('Create a GitHub issue for the recurring alarms on Boiler Feed Pump 101.'),
    { type: 'plan_created', data: { plan: approvalPlan } },
    { type: 'step_started', data: { step_id: 'issue', attempt: 1, arguments: {} } },
    { type: 'step_completed', data: { step: draftedStep } },
    { type: 'approval_required', data: { approval, step: awaitingStep } },
    {
      type: 'evidence_ready',
      data: {
        evidence: emptyEvidence({
          gaps: ['issue-tracker.create_issue changes data and is waiting for your approval.'],
          awaiting_approval: ['issue-tracker.create_issue'],
        }),
      },
    },
    { type: 'answer_completed', data: { answer: draftAnswer, steps: [draftedStep, awaitingStep] } },
  ],
  APPROVAL_RUN_ID,
);

export const approvalRunCompleted: RunEvent = {
  type: 'run_completed',
  run_id: APPROVAL_RUN_ID,
  sequence: approvalEvents.length + 1,
  timestamp: at(400),
  data: { status: 'completed', duration_ms: 400 },
};

export const executedOutcome: ApprovalOutcome = {
  approval: { ...approval, status: 'executed', decided_at: at(60_000) },
  step: {
    ...awaitingStep,
    status: 'completed',
    output: { issue_number: 42, url: 'https://github.com/example/plant-ops/issues/42' },
    attempts: 1,
    duration_ms: 310,
    finished_at: at(60_310),
  },
  output: { issue_number: 42, url: 'https://github.com/example/plant-ops/issues/42' },
  error: null,
  gaps: [],
};

export const rejectedOutcome: ApprovalOutcome = {
  approval: { ...approval, status: 'rejected', decided_at: at(60_000) },
  step: { ...awaitingStep, status: 'rejected' },
  output: null,
  error: null,
  gaps: ['issue-tracker.create_issue was rejected and not carried out.'],
};

const approvalInvalid: StepError = {
  code: 'APPROVAL_INVALID',
  message: 'The approval token does not match the arguments.',
  retryable: false,
  upstream_status: null,
  details: null,
};

export const failedOutcome: ApprovalOutcome = {
  approval: { ...approval, status: 'failed', decided_at: at(60_000) },
  step: { ...awaitingStep, status: 'failed', error: approvalInvalid, attempts: 1 },
  output: null,
  error: approvalInvalid,
  gaps: [
    'issue-tracker.create_issue failed (APPROVAL_INVALID): The approval token does not match the arguments.',
  ],
};

// --- A clarification ----------------------------------------------------------

export const CLARIFICATION_RUN_ID = 'run-clarification';

export const clarificationEvents: RunEvent[] = sequence(
  [
    runStarted('Investigate the pump.'),
    {
      type: 'clarification_requested',
      data: {
        question: 'Which pump do you mean?',
        suggestions: ['Investigate Boiler Feed Pump 101', 'Investigate Boiler Feed Pump 102'],
      },
    },
    { type: 'run_completed', data: { status: 'clarification', duration_ms: 12.4 } },
  ],
  CLARIFICATION_RUN_ID,
);

// --- A recall: the acceptance run replayed from the store ---------------------

export const RECALL_RUN_ID = 'run-recall';

export const recallAnswer: Answer = emptyAnswer(
  'The previous answer ran 9 steps: 8 tool calls on 2 MCP servers and 1 document retrieval.',
  {
    confidence: 'high',
    confidence_reason: 'Taken directly from the recorded execution trace.',
  },
);

export const recallEvents: RunEvent[] = sequence(
  [
    runStarted('Which MCP server and tool handled each step?'),
    {
      type: 'plan_created',
      data: {
        plan: { ...acceptance.plan, intent: 'explain_trace', planner: 'memory' },
        replayed: true,
      },
    },
    ...acceptance.steps.map((step): EventBody => ({
      type: 'step_completed',
      data: { step, replayed: true },
    })),
    { type: 'evidence_ready', data: { evidence: acceptance.evidence } },
    { type: 'answer_completed', data: { answer: recallAnswer, steps: acceptance.steps } },
    { type: 'run_completed', data: { status: 'completed', duration_ms: 8.1 } },
  ],
  RECALL_RUN_ID,
);
