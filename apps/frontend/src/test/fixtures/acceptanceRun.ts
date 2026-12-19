// The acceptance scenario as the backend would report it: an investigation of
// recurring alarms on Boiler Feed Pump 101 that chains eight tool calls on two
// MCP servers and one document retrieval into a cited answer.

import type { RunEvent } from '../../api/events';
import type { Answer, EvidenceBundle, Plan, StepRun, ToolEvidence } from '../../api/types';
import { conflicts, documents, quarantined } from './acceptanceEvidence';
import {
  completedStep,
  CONVERSATION_ID,
  REQUEST_ID,
  retrievalStep,
  sequence,
  type EventBody,
  toolStep,
  TRACE_ID,
} from './builders';

const ALARM = 'alarm-management';
const MAINTENANCE = 'maintenance-workorders';
const PERIOD = { start_time: '2026-04-02T00:00:00Z', end_time: '2026-07-01T00:00:00Z' };
const ASSET_ID = 'AST-NP-U1-BFP-101';

export const MESSAGE =
  'Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the last 90 days, ' +
  'identify likely contributing factors, retrieve the relevant operating procedure, and ' +
  'provide recommended actions with source evidence.';

const planSteps = {
  asset: toolStep('asset', ALARM, 'search_assets', "Resolve 'Boiler Feed Pump 101' to an asset", {
    query: 'Boiler Feed Pump 101',
    limit: 5,
  }),
  metadata: toolStep(
    'metadata',
    ALARM,
    'get_asset_metadata',
    'Read design limits, alarm setpoints and related equipment',
    { asset_id: '{{asset: results[0].asset_id}}' },
    ['asset'],
  ),
  summary: toolStep(
    'summary',
    ALARM,
    'get_alarm_summary',
    'Count the alarms by name to find what recurs',
    { asset_ids: ['{{asset: results[0].asset_id}}'], time_range: PERIOD, group_by: ['alarm_name'] },
    ['asset'],
  ),
  trend: toolStep(
    'trend',
    ALARM,
    'get_alarm_trends',
    'See whether the alarm rate is rising or falling',
    { asset_ids: ['{{asset: results[0].asset_id}}'], time_range: PERIOD, bucket: 'weekly' },
    ['asset'],
  ),
  correlation: toolStep(
    'correlation',
    ALARM,
    'analyze_alarm_correlation',
    'Find alarms that follow one another, as pointers to the cause',
    { asset_ids: ['{{asset: results[0].asset_id}}'], time_range: PERIOD, lag_window_minutes: 30 },
    ['asset'],
  ),
  latest: toolStep(
    'latest',
    ALARM,
    'get_alarms',
    'Find the most recent matching alarm',
    { asset_id: '{{asset: results[0].asset_id}}', page_size: 1, sort_order: 'desc' },
    ['asset'],
  ),
  recommendations: toolStep(
    'recommendations',
    ALARM,
    'get_operator_recommendations',
    'Read the recommended operator actions and probable causes',
    { alarm_id: '{{latest: alarms[0].alarm_id}}', include_related: true },
    ['latest'],
  ),
  maintenance: toolStep(
    'maintenance',
    MAINTENANCE,
    'get_maintenance_history',
    'Read maintenance history and overdue preventive tasks',
    { asset_tag: '{{asset: results[0].tag}}', since: PERIOD.start_time },
    ['asset'],
  ),
  documents: retrievalStep(
    'documents',
    'Retrieve the operating procedure and troubleshooting guidance',
    '{{asset: results[0].asset_type}} {{summary: groups[:3].key.alarm_name}} operating procedure',
    ['asset', 'summary'],
  ),
};

export const plan: Plan = {
  intent: 'investigate_asset_alarms',
  goal: MESSAGE,
  planner: 'rule-based',
  steps: Object.values(planSteps),
  assumptions: ['"Last 90 days" is counted back from the reference time of the alarm system.'],
  time_range: PERIOD,
};

/** The step records as the executor reports them, before evidence is assigned. */
const executedSteps: StepRun[] = [
  completedStep(planSteps.asset, 100, 242, {
    arguments: { query: 'Boiler Feed Pump 101', limit: 5 },
    output: {
      results: [
        {
          asset_id: ASSET_ID,
          asset_name: 'Boiler Feed Pump 101',
          tag: 'BFP-101',
          asset_type: 'pump',
          site: 'NorthPlant',
          unit: 'Unit 1',
        },
      ],
      count: 1,
    },
  }),
  completedStep(planSteps.metadata, 250, 371, {
    arguments: { asset_id: ASSET_ID },
    output: {
      asset_id: ASSET_ID,
      design_limits: { suction_pressure_min_bar: 2.5, bearing_temperature_max_c: 85 },
      related_assets: ['AST-NP-U1-BFP-102'],
    },
  }),
  completedStep(planSteps.summary, 250, 498, {
    arguments: { asset_ids: [ASSET_ID], time_range: PERIOD, group_by: ['alarm_name'] },
    output: {
      totals: { alarm_count: 47 },
      groups: [
        { key: { alarm_name: 'Low Suction Pressure' }, kpis: { alarm_count: 21 } },
        { key: { alarm_name: 'High Bearing Temperature' }, kpis: { alarm_count: 14 } },
        { key: { alarm_name: 'High Vibration' }, kpis: { alarm_count: 12 } },
      ],
    },
  }),
  completedStep(planSteps.trend, 250, 455, {
    arguments: { asset_ids: [ASSET_ID], time_range: PERIOD, bucket: 'weekly' },
    output: { bucket: 'weekly', direction: 'rising', points: [2, 3, 3, 4, 5, 6, 7, 8, 9] },
  }),
  completedStep(planSteps.correlation, 260, 902, {
    attempts: 2,
    upstream_attempts: 3,
    arguments: { asset_ids: [ASSET_ID], time_range: PERIOD, lag_window_minutes: 30 },
    output: {
      pairs: [
        {
          first: 'Low Suction Pressure',
          second: 'High Bearing Temperature',
          support: 9,
          median_lag_minutes: 12,
        },
      ],
    },
  }),
  completedStep(planSteps.latest, 260, 388, {
    arguments: { asset_id: ASSET_ID, page_size: 1, sort_order: 'desc' },
    output: {
      alarms: [{ alarm_id: 'ALM-000912', alarm_name: 'Low Suction Pressure', severity: 'high' }],
      pagination: { page: 1, page_size: 1, total: 35 },
    },
  }),
  completedStep(planSteps.recommendations, 400, 534, {
    arguments: { alarm_id: 'ALM-000912', include_related: true },
    output: {
      probable_causes: ['Suction strainer fouling', 'Low deaerator level'],
      recommendations: [{ action: 'Check the suction strainer differential pressure' }],
    },
  }),
  completedStep(planSteps.maintenance, 250, 331, {
    arguments: { asset_tag: 'BFP-101', since: PERIOD.start_time },
    output: {
      work_orders: [{ work_order_id: 'WO-2026-0412', title: 'Replace drive-end bearing' }],
      overdue_tasks: [{ task: 'Suction strainer cleaning', days_overdue: 21 }],
    },
  }),
  completedStep(planSteps.documents, 510, 640, {
    arguments: { query: 'pump Low Suction Pressure operating procedure', top_k: 6 },
    output: { confidence: 'high', chunks: 4, quarantined: 1 },
  }),
];

/** The final step records: completed tool steps carry their evidence identifier. */
export const steps: StepRun[] = executedSteps.map((step, index) =>
  step.kind === 'tool' ? { ...step, evidence_id: `T${index + 1}` } : step,
);

const tools: ToolEvidence[] = steps
  .filter((step) => step.kind === 'tool')
  .map((step) => ({
    id: step.evidence_id ?? '',
    step_id: step.step_id,
    server: step.server ?? '',
    tool: step.tool ?? '',
    purpose: step.purpose,
    arguments: step.arguments ?? {},
    output: step.output,
    trace_id: step.trace_id,
  }));

export const evidence: EvidenceBundle = {
  tools,
  documents,
  quarantined,
  conflicts,
  gaps: [],
  awaiting_approval: [],
  retrieval_confidence: 'high',
  retrieval_query: 'pump Low Suction Pressure operating procedure',
};

export const answer: Answer = {
  summary: {
    text:
      'Boiler Feed Pump 101 raised 47 high-severity alarms in 90 days, led by Low Suction ' +
      'Pressure, and the weekly rate is rising. Applicable guidance: SOP-BFP-001 rev C.',
    citations: ['T3', 'T4', 'D1'],
    supported: true,
  },
  findings: [
    {
      text: 'Low Suction Pressure recurred 21 times and High Bearing Temperature 14 times.',
      citations: ['T3'],
      supported: true,
    },
  ],
  contributing_factors: [
    {
      text: 'Low Suction Pressure is followed by High Bearing Temperature within 12 minutes.',
      citations: ['T5'],
      supported: true,
    },
    {
      text: 'Suction strainer cleaning is 21 days overdue.',
      citations: ['T8'],
      supported: true,
    },
    {
      text: 'The standby pump may have been unavailable during the period.',
      citations: [],
      supported: false,
    },
  ],
  recommended_actions: [
    {
      text:
        'SOP-BFP-001 rev C, 4.2 Low Suction Pressure: if suction pressure stays below 2.5 bar ' +
        'for 10 minutes, start Boiler Feed Pump 102 and stop Boiler Feed Pump 101.',
      citations: ['D1'],
      supported: true,
    },
    {
      text: 'Check the suction strainer differential pressure.',
      citations: ['T7', 'D2'],
      supported: true,
    },
  ],
  evidence_influence: [
    {
      text:
        'SOP-BFP-001 rev C was retrieved because the tool results point to Low Suction ' +
        'Pressure. Its guidance is the basis of the recommended action that cites it.',
      citations: ['D1', 'T3'],
      supported: true,
    },
  ],
  conflicts: [{ text: conflicts[0]?.description ?? '', citations: ['D1', 'D3'], supported: true }],
  gaps: [],
  confidence: 'medium',
  confidence_reason: 'The documents contain a superseded revision.',
  drafts: [],
  synthesizer: 'template',
};

function stepById(stepId: string): StepRun {
  const step = executedSteps.find((candidate) => candidate.step_id === stepId);
  if (step === undefined) {
    throw new Error(`The fixture has no step ${stepId}`);
  }
  return step;
}

/** The events of steps that run concurrently: all start, then all complete. */
function round(stepIds: string[]): EventBody[] {
  const members = stepIds.map(stepById);
  return [
    ...members.map((step): EventBody => ({
      type: 'step_started',
      data: { step_id: step.step_id, attempt: 1, arguments: step.arguments ?? {} },
    })),
    ...members.map((step): EventBody => ({ type: 'step_completed', data: { step } })),
  ];
}

/** Every event of the run, in the order the backend publishes them. */
export const events: RunEvent[] = sequence([
  {
    type: 'run_started',
    data: {
      conversation_id: CONVERSATION_ID,
      request_id: REQUEST_ID,
      trace_id: TRACE_ID,
      message: MESSAGE,
      mode: 'offline',
    },
  },
  { type: 'plan_created', data: { plan } },
  ...round(['asset']),
  ...round(['metadata', 'summary', 'trend', 'correlation', 'latest', 'maintenance']),
  ...round(['recommendations', 'documents']),
  { type: 'evidence_ready', data: { evidence } },
  { type: 'answer_completed', data: { answer, steps } },
  { type: 'run_completed', data: { status: 'completed', duration_ms: 1184.52 } },
]);
