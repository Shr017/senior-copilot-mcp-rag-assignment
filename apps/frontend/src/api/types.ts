// Wire types of the copilot backend. Each interface mirrors one pydantic model
// of `apps/backend/copilot/domain` field for field, so names are snake_case and
// timestamps are ISO 8601 strings in UTC, exactly as they are serialised.

export type JsonObject = Record<string, unknown>;

// --- tools.py ---------------------------------------------------------------

export type ServerStatus = 'available' | 'unavailable';

export interface ToolDescriptor {
  server: string;
  name: string;
  title: string;
  description: string;
  input_schema: JsonObject;
  output_schema: JsonObject | null;
  read_only: boolean;
  requires_approval: boolean;
}

export interface ServerDescriptor {
  name: string;
  url: string;
  status: ServerStatus;
  error: string | null;
  protocol_version: string | null;
  server_version: string | null;
  instructions: string | null;
  tools: ToolDescriptor[];
  checked_at: string;
}

// --- plan.py ----------------------------------------------------------------

export type StepKind = 'tool' | 'retrieval';
export type PlannerName = 'llm' | 'rule-based' | 'memory';

export interface PlanTimeRange {
  start_time: string;
  end_time: string;
}

export interface PlanStep {
  id: string;
  kind: StepKind;
  purpose: string;
  server: string | null;
  tool: string | null;
  arguments: JsonObject;
  for_each: string | null;
  max_items: number | null;
  query: string | null;
  fallback_query: string | null;
  filters: JsonObject;
  top_k: number | null;
  depends_on: string[];
  unavailable_reason: string | null;
}

export interface Plan {
  intent: string;
  goal: string;
  planner: PlannerName;
  steps: PlanStep[];
  assumptions: string[];
  time_range: PlanTimeRange | null;
}

// --- run.py -----------------------------------------------------------------

export type StepStatus =
  | 'pending'
  | 'running'
  | 'retrying'
  | 'completed'
  | 'failed'
  | 'skipped'
  | 'awaiting_approval'
  | 'rejected';

export type RunStatus = 'completed' | 'partial' | 'clarification' | 'failed';

export interface StepError {
  code: string;
  message: string;
  retryable: boolean;
  upstream_status: number | null;
  details: JsonObject[] | null;
}

export interface StepRun {
  step_id: string;
  kind: StepKind;
  purpose: string;
  server: string | null;
  tool: string | null;
  depends_on: string[];
  status: StepStatus;
  arguments: JsonObject | null;
  output: unknown;
  error: StepError | null;
  attempts: number;
  upstream_attempts: number | null;
  upstream_status: number | null;
  upstream_trace_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  trace_id: string | null;
  evidence_id: string | null;
  skip_reason: string | null;
  approval_id: string | null;
}

// --- evidence.py ------------------------------------------------------------

export type RetrievalConfidence = 'high' | 'medium' | 'low' | 'none';

export interface ToolEvidence {
  id: string;
  step_id: string;
  server: string;
  tool: string;
  purpose: string;
  arguments: JsonObject;
  output: unknown;
  trace_id: string | null;
}

export interface DocumentEvidence {
  id: string;
  step_id: string;
  chunk_id: string;
  doc_id: string;
  title: string;
  doc_type: string;
  revision: string;
  status: string;
  section_path: string[];
  source_file: string;
  start_line: number | null;
  end_line: number | null;
  page: number | null;
  citation: string;
  text: string;
  fused_score: number;
  dense_score: number | null;
  lexical_score: number | null;
  quarantined: boolean;
  injection_findings: string[];
}

export interface Conflict {
  description: string;
  evidence_ids: string[];
}

export interface EvidenceBundle {
  tools: ToolEvidence[];
  documents: DocumentEvidence[];
  quarantined: DocumentEvidence[];
  conflicts: Conflict[];
  gaps: string[];
  /** Writes that wait for approval, each as 'server.tool'. */
  awaiting_approval: string[];
  retrieval_confidence: RetrievalConfidence | null;
  retrieval_query: string | null;
}

// --- answer.py --------------------------------------------------------------

export type Confidence = 'high' | 'medium' | 'low';
export type SynthesizerName = 'llm' | 'template';
export type DraftKind = 'github_issue' | 'work_order' | 'escalation_summary';

export interface Statement {
  text: string;
  citations: string[];
  supported: boolean;
}

export interface Draft {
  kind: DraftKind;
  title: string;
  body: string;
  step_id: string | null;
  labels: string[];
}

export interface Answer {
  summary: Statement;
  findings: Statement[];
  contributing_factors: Statement[];
  recommended_actions: Statement[];
  evidence_influence: Statement[];
  conflicts: Statement[];
  gaps: string[];
  confidence: Confidence;
  confidence_reason: string;
  drafts: Draft[];
  synthesizer: SynthesizerName;
}

// --- approval.py ------------------------------------------------------------

/**
 * `executing` is recorded before an approved write is sent. A request that
 * stays in that state was interrupted before its result could be recorded;
 * the backend never sends it again by itself.
 */
export type ApprovalStatus =
  'pending' | 'executing' | 'executed' | 'rejected' | 'failed' | 'expired';
export type ApprovalDecision = 'approve' | 'reject';

export interface ApprovalRequest {
  approval_id: string;
  run_id: string;
  conversation_id: string;
  step_id: string;
  server: string;
  tool: string;
  arguments: JsonObject;
  summary: string;
  status: ApprovalStatus;
  created_at: string;
  expires_at: string;
  decided_at: string | null;
}

// --- record.py --------------------------------------------------------------

export interface AssetMemory {
  asset_id: string;
  asset_name: string;
  tag: string;
  asset_type: string;
  site: string;
  unit: string;
}

export interface TurnMemory {
  intent: string;
  asset: AssetMemory | null;
  time_range: PlanTimeRange | null;
}

/** Why the orchestration of a run failed. */
export interface RunFailure {
  code: string;
  message: string;
}

export interface Clarification {
  question: string;
  suggestions: string[];
}

export interface RunRecord {
  run_id: string;
  conversation_id: string;
  request_id: string;
  trace_id: string;
  message: string;
  mode: string;
  status: RunStatus;
  created_at: string;
  duration_ms: number;
  plan: Plan | null;
  steps: StepRun[];
  evidence: EvidenceBundle;
  answer: Answer | null;
  clarification: Clarification | null;
  memory: TurnMemory | null;
  error: RunFailure | null;
}

// --- HTTP interface ---------------------------------------------------------

export type RunMode = 'llm' | 'offline';

export interface ChatRequest {
  message: string;
  conversation_id?: string;
}

export interface ServersResponse {
  servers: ServerDescriptor[];
}

export interface ConversationResponse {
  conversation_id: string;
  runs: RunRecord[];
  /** The approvals the runs asked for, as they stand now. */
  approvals: ApprovalRequest[];
}

export interface ApprovalOutcome {
  approval: ApprovalRequest;
  step: StepRun | null;
  output: unknown;
  error: StepError | null;
  /** What the run still lacks after the decision; null if the run is not stored. */
  gaps: string[] | null;
}

export interface DocumentSummary {
  source_file: string;
  doc_id: string;
  title: string;
  doc_type: string;
  revision: string;
  status: string;
  effective_date: string;
  asset_classes: string[];
  applies_to: string[];
  site: string;
  owner: string;
  supersedes: string | null;
  chunk_count: number;
  quarantined_chunks: number;
}

export interface DocumentsResponse {
  documents: DocumentSummary[];
}

export interface AppConfig {
  app_name: string;
  app_version: string;
  mode: RunMode;
  llm: {
    provider: string;
    /** Null in offline mode, where no language model is configured. */
    model: string | null;
  };
  example_requests: string[];
}
