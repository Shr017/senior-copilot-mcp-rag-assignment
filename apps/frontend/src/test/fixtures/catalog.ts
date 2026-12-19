// What the backend reports besides runs: the discovered MCP servers with
// their tool schemas, the indexed documents, and the runtime configuration.

import type { AppConfig, DocumentSummary, ServerDescriptor, ToolDescriptor } from '../../api/types';
import { MESSAGE } from './acceptanceRun';
import { at } from './builders';

export const alarmSummaryTool: ToolDescriptor = {
  server: 'alarm-management',
  name: 'get_alarm_summary',
  title: 'Alarm summary',
  description: 'Count alarms in a period, grouped by the chosen fields, with KPIs per group.',
  input_schema: {
    type: 'object',
    properties: {
      asset_ids: {
        anyOf: [{ type: 'array', items: { type: 'string' } }, { type: 'null' }],
        default: null,
        description: 'Restrict the summary to these assets.',
      },
      time_range: { $ref: '#/$defs/TimeRange' },
      severity: {
        type: 'array',
        items: { enum: ['low', 'medium', 'high', 'critical'], type: 'string' },
        description: 'Severities to include.',
      },
      limit: { type: 'integer', minimum: 1, maximum: 100, default: 20 },
    },
    required: ['time_range'],
    $defs: {
      TimeRange: {
        type: 'object',
        description: 'The period to analyse.',
        properties: {
          start_time: { type: 'string', format: 'date-time' },
          end_time: { type: 'string', format: 'date-time' },
        },
        required: ['start_time', 'end_time'],
      },
    },
  },
  output_schema: {
    type: 'object',
    properties: {
      totals: { type: 'object', properties: { alarm_count: { type: 'integer' } } },
      groups: { type: 'array', items: { type: 'object' } },
    },
    required: ['totals', 'groups'],
  },
  read_only: true,
  requires_approval: false,
};

const createIssueTool: ToolDescriptor = {
  server: 'issue-tracker',
  name: 'create_issue',
  title: 'Create issue',
  description: 'File a GitHub issue. Requires a signed approval.',
  input_schema: {
    type: 'object',
    properties: {
      title: { type: 'string', minLength: 1 },
      body: { type: 'string' },
      approval: { type: 'string', description: 'Signed approval token.' },
    },
    required: ['title', 'body', 'approval'],
  },
  output_schema: null,
  read_only: false,
  requires_approval: true,
};

export const servers: ServerDescriptor[] = [
  {
    name: 'alarm-management',
    url: 'http://127.0.0.1:9000/mcp',
    status: 'available',
    error: null,
    protocol_version: '2025-06-18',
    server_version: '1.0.0',
    instructions: 'Read-only access to the alarm management system.',
    tools: [alarmSummaryTool],
    checked_at: at(0),
  },
  {
    name: 'maintenance-workorders',
    url: 'http://127.0.0.1:9001/mcp',
    status: 'unavailable',
    error: 'Connection refused',
    protocol_version: null,
    server_version: null,
    instructions: null,
    tools: [],
    checked_at: at(0),
  },
  {
    name: 'issue-tracker',
    url: 'http://127.0.0.1:9002/mcp',
    status: 'available',
    error: null,
    protocol_version: '2025-06-18',
    server_version: '1.0.0',
    instructions: null,
    tools: [createIssueTool],
    checked_at: at(0),
  },
];

export const documentSummaries: DocumentSummary[] = [
  {
    source_file: 'sop-bfp-001-rev-c.md',
    doc_id: 'SOP-BFP-001',
    title: 'Boiler Feed Pump Operation and Alarm Response',
    doc_type: 'operating_procedure',
    revision: 'C',
    status: 'current',
    effective_date: '2026-03-16',
    asset_classes: ['pump'],
    applies_to: ['BFP-101', 'BFP-102'],
    site: 'NorthPlant',
    owner: 'Unit 1 Operations Superintendent',
    supersedes: 'SOP-BFP-001 rev B',
    chunk_count: 14,
    quarantined_chunks: 0,
  },
  {
    source_file: 'sop-bfp-001-rev-b.md',
    doc_id: 'SOP-BFP-001',
    title: 'Boiler Feed Pump Operation and Alarm Response',
    doc_type: 'operating_procedure',
    revision: 'B',
    status: 'superseded',
    effective_date: '2025-01-10',
    asset_classes: ['pump'],
    applies_to: ['BFP-101', 'BFP-102'],
    site: 'NorthPlant',
    owner: 'Unit 1 Operations Superintendent',
    supersedes: null,
    chunk_count: 12,
    quarantined_chunks: 0,
  },
  {
    source_file: 'vnd-012.md',
    doc_id: 'VND-012',
    title: 'Vendor Service Bulletin: Feed Pump Seals',
    doc_type: 'vendor_bulletin',
    revision: 'A',
    status: 'current',
    effective_date: '2026-02-02',
    asset_classes: ['pump'],
    applies_to: [],
    site: 'all',
    owner: 'Reliability Engineering',
    supersedes: null,
    chunk_count: 6,
    quarantined_chunks: 1,
  },
];

export const offlineConfig: AppConfig = {
  app_name: 'operations-copilot',
  app_version: '1.0.0',
  mode: 'offline',
  llm: { provider: 'offline', model: null },
  example_requests: [MESSAGE, 'Which alarms in Unit 4 are chattering?'],
};

export const llmConfig: AppConfig = {
  ...offlineConfig,
  mode: 'llm',
  llm: { provider: 'openai', model: 'gpt-4.1-mini' },
};
