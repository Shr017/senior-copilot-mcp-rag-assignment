# Multi-MCP Enterprise Operations Copilot: Design Specification

| | |
|---|---|
| Status | Implemented. Sections 4.4 and 4.6 were updated to match the implementation. |
| Date | 2026-12-18 |
| Author | Shravan Jois |
| Use case | Multi-MCP Enterprise Operations Copilot |

## 1. Purpose

An operations engineer asks a question in plain language, for example:

> Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the
> last 90 days, identify likely contributing factors, retrieve the relevant
> operating procedure, and provide recommended actions with source evidence.

The copilot answers by discovering tools on several MCP servers, chaining them
across servers, retrieving supporting procedures through document RAG, and
combining both into one grounded answer. Every claim carries a citation, and
every step shows which MCP server and tool produced it.

## 2. Goals and non-goals

Goals:

1. One complete vertical slice in which MCP and RAG take part in the same
   workflow.
2. Three independently runnable MCP servers with typed, validated contracts.
3. A copilot that selects tools from discovered schemas, never from a
   hard-coded script for the sample questions.
4. Deterministic behaviour under test: the whole system runs without an LLM
   key and without network access.
5. Security by structure: retrieved text cannot trigger a tool call, and no
   write happens without a human decision that the server can verify.
6. Repeatable packaging: `docker compose up --build`, health checks, CI.

Non-goals:

- Multi-tenant authentication, user accounts, role management.
- Horizontal scaling, message queues, distributed tracing back ends.
- Fine-tuned or self-hosted language models.
- A general workflow engine. The plan language is deliberately small.

## 3. Architecture overview

```
                        +---------------------------+
                        |  GUI (React + TypeScript) |
                        +-------------+-------------+
                                      | HTTPS, server-sent events
                        +-------------v-------------+
                        |   Copilot backend (API)   |
                        |                           |
   +--------------------+  Planner -> Plan validator|
   |                    |  Executor                 +-------------------+
   |                    |  Evidence reconciler      |                   |
   |                    |  Synthesizer              |                   |
   |                    |  Approval service         |                   |
   |                    +---+-------------------+---+                   |
   |  LLM provider port     | MCP tool registry | Retrieval service     |
   |  (OpenAI, Azure,       | (MCP client)      | (hybrid search)       |
   |   offline)             |                   |                       |
   |                        | MCP, bearer auth  |                       |
   |        +---------------+-------+-----------+----+          +-------v------+
   |        |                       |                |          | Vector index |
   |  +-----v------+   +------------v----+   +-------v-----+    | (Qdrant) and |
   |  | alarm-     |   | maintenance-    |   | issue-      |    | BM25 index   |
   |  | management |   | workorders      |   | tracker     |    +-------^------+
   |  | MCP server |   | MCP server      |   | MCP server  |            |
   |  +-----+------+   +--------+--------+   +------+------+    +-------+------+
   |        | HTTP, bearer      | SQL               | HTTPS     | Ingestion    |
   |  +-----v------+   +--------v--------+   +------v------+    | pipeline     |
   |  | Alarm API  |   | Maintenance DB  |   | GitHub API  |    +-------^------+
   |  | simulator  |   | (SQLite)        |   | or local    |            |
   |  +------------+   +-----------------+   | issue store |    +-------+------+
   |                                         +-------------+    | Document     |
   +--> structured JSON logs, trace identifiers on every hop    | corpus       |
                                                                +--------------+
```

Two paths leave the copilot backend and meet again in the synthesizer:

- **MCP path**: registry, MCP client, MCP server, connector, source system.
- **RAG path**: ingestion pipeline, index, retrieval service.

The backend never calls the Alarm API, the maintenance database, or GitHub
directly. Those are reachable only through MCP tools.

## 4. Components

### 4.1 Alarm Management API simulator

A FastAPI service that implements the contract in `postman/`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness, no authentication |
| GET | `/assets/search` | Search assets by name, with optional site and unit |
| GET | `/assets/{asset_id}/metadata` | Design limits, setpoints, related assets |
| GET | `/alarms` | Filtered, sorted, paginated alarm list |
| GET | `/alarms/{alarm_id}` | Single alarm |
| POST | `/alarms/summary` | Grouped counts and KPIs |
| POST | `/alarms/trends` | Time-bucketed metrics |
| POST | `/alarms/correlation` | Co-occurring alarm pairs within a lag window |
| POST | `/alarms/flood-analysis` | Flood windows for a unit |
| POST | `/alarms/rationalization-candidates` | Recurring, stale and chattering alarms |
| POST | `/alarms/priority-score` | Priority score for one alarm |
| POST | `/recommendations/operator-actions` | Recommended operator actions for one alarm |
| POST | `/calculation-code/generate` | Register a KPI calculation, returns `calculation_id` |
| POST | `/calculation-code/execute` | Run a registered calculation |
| GET | `/analytics/kpi-definitions` | KPI catalogue |

Behaviour:

- **Authentication**: `Authorization: Bearer <token>` on every route except
  `/health`. Missing or wrong token returns 401 with a JSON error body.
- **Trace metadata**: the request headers `trace_id`, `x-client-id` and
  `x-metadata-tag` are echoed in the response headers and in a `meta` object in
  the body. A trace identifier is generated when the caller sends none.
- **Pagination**: `page` and `page_size`, with totals in a `pagination` object.
- **Errors**: one JSON error shape for 400, 401, 404, 422 and 5xx.
- **Dataset**: generated from a fixed seed. Three sites (NorthPlant,
  SouthPlant, EastRefinery), five units, and assets that include Boiler Feed
  Pump 101 and 102, several compressors, and motors in Unit 5. The data contains
  designed patterns: recurring low-suction-pressure and bearing-temperature
  alarms on Boiler Feed Pump 101, an alarm flood in Unit 2, stale alarms in
  Unit 1, chattering alarms in Unit 4, and active alarms at EastRefinery.
- **Data clock**: all timestamps are anchored to a reference time,
  `2026-07-01T00:00:00Z` by default, which matches the Postman variables.
  Setting `SIMULATOR_REFERENCE_TIME=now` shifts the dataset to end at the
  current time. The reference time is reported by `/health`.
- **Calculations**: `calculation_type` maps to a built-in function. The service
  returns the formula as text but never executes submitted code.
- **Fault injection**: an authenticated `/admin/faults` route makes a chosen
  path return errors, respond slowly, or fail a set number of times. It exists
  so retry, timeout and partial-failure handling can be demonstrated and
  tested. It is disabled unless `SIMULATOR_ENABLE_FAULTS=true`.

### 4.2 MCP servers

All three servers use the official `mcp` Python SDK and share one small
toolkit, so that cross-cutting behaviour is identical everywhere:

- A `ToolSpec` record: name, description, input model, output model, handler,
  and a read-only or write annotation.
- Input validation against the input model before the handler runs.
- Output validation against the output model before the result is returned.
- One error taxonomy, returned as an MCP error result with a machine-readable
  body: `code`, `message`, `retryable`, `upstream_status`, `trace_id`.
- Result metadata on every call: `trace_id`, `duration_ms`, `attempts`,
  `upstream_status`.
- Bearer authentication on the HTTP transport, plus an unauthenticated
  `/health` route.
- Structured JSON logs with secret redaction.
- Two transports: streamable HTTP for the composed system, stdio for running a
  server on its own.

Error codes: `INVALID_ARGUMENT`, `NOT_FOUND`, `UNAUTHENTICATED`,
`PERMISSION_DENIED`, `UPSTREAM_TIMEOUT`, `UPSTREAM_UNAVAILABLE`,
`UPSTREAM_ERROR`, `RATE_LIMITED`, `APPROVAL_REQUIRED`, `APPROVAL_INVALID`,
`INTERNAL`.

**`alarm-management`** wraps the simulator.

| Tool | Source operation |
|---|---|
| `get_system_status` | `GET /health`, including the reference time |
| `search_assets` | `GET /assets/search` |
| `get_asset_metadata` | `GET /assets/{id}/metadata` |
| `get_alarms` | `GET /alarms`, one page or all pages up to a cap |
| `get_alarm_details` | `GET /alarms/{id}` |
| `get_alarm_summary` | `POST /alarms/summary` |
| `get_alarm_trends` | `POST /alarms/trends` |
| `analyze_alarm_correlation` | `POST /alarms/correlation` |
| `analyze_alarm_flood` | `POST /alarms/flood-analysis` |
| `get_rationalization_candidates` | `POST /alarms/rationalization-candidates` |
| `score_alarm_priority` | `POST /alarms/priority-score` |
| `get_operator_recommendations` | `POST /recommendations/operator-actions` |
| `generate_kpi_calculation` | `POST /calculation-code/generate` |
| `execute_kpi_calculation` | `POST /calculation-code/execute` |
| `get_kpi_definitions` | `GET /analytics/kpi-definitions` |

The connector behind it sets the bearer token and the three trace headers on
every request, applies a per-request timeout, and retries timeouts, connection
errors and 429, 502, 503, 504 responses with exponential backoff and jitter up
to a configured number of attempts. All fifteen operations are read-only, so
retrying them is safe.

**`maintenance-workorders`** is a candidate-built enterprise mock over SQLite.

| Tool | Kind | Purpose |
|---|---|---|
| `get_maintenance_history` | read | Past work on an asset within a period |
| `search_work_orders` | read | Work orders by asset, status, priority, text |
| `get_work_order` | read | One work order |
| `draft_work_order` | read | Build a work-order draft, nothing is stored |
| `create_work_order` | write | Store a work order, requires approval |

Every query is parameterised. Sort columns and directions come from an
allow-list and are never interpolated from input.

**`issue-tracker`** prepares and files GitHub issues.

| Tool | Kind | Purpose |
|---|---|---|
| `draft_issue` | read | Build title, body and labels, nothing is sent |
| `search_issues` | read | Find existing issues to avoid duplicates |
| `create_issue` | write | File the issue, requires approval |

With `GITHUB_TOKEN` and `GITHUB_REPOSITORY` set it calls the GitHub REST API.
Without them it uses a local store with the same interface, so the workflow is
demonstrable offline.

### 4.3 Write approval

Write tools require an `approval` argument. It is a token that binds four
things together: the tool name, a hash of the exact arguments, an expiry time,
and a single-use nonce. The token is signed with HMAC-SHA256 using a key that
only the approval service and the MCP servers hold.

1. A plan may contain a write step, but the executor never runs it. It emits
   an approval request showing the exact arguments.
2. The GUI shows the request. The user approves or rejects.
3. On approval, the approval service signs the token and the backend calls the
   write tool with it.
4. The server verifies signature, expiry, argument hash and nonce. Any
   mismatch returns `APPROVAL_INVALID`.

The language model never sees the signing key, so no generated plan and no
retrieved document can forge an approval.

### 4.4 Copilot backend

**Tool registry (MCP client).** Reads the list of servers from a configuration
file, connects to each one, lists its tools, and caches name, description,
input schema, output schema and annotations. A server that cannot be reached is
recorded as unavailable with the reason, and the remaining servers stay usable.
Calls go through the registry, which validates arguments against the discovered
input schema, applies a per-call timeout, retries read-only tools on transport
failures and retryable errors, and never retries write tools.

**Planner.** Turns a request plus conversation context into a plan. Two
implementations sit behind one interface:

- `LlmPlanner` gives the model the discovered tool catalogue and the plan
  schema, and receives a plan as JSON. Invalid plans are returned to the model
  with the validation errors, for at most two corrections.
- `RuleBasedPlanner` classifies intent and extracts entities (asset, period,
  severity, site, unit) with deterministic rules, then builds the plan from a
  playbook for that intent. It checks each tool against the registry and drops
  steps whose tool is unavailable.

A planner may also return a clarification request instead of a plan when the
request lacks something essential.

**Plan.** A directed acyclic graph of steps.

```
Step
  id            "s3"
  kind          "tool" or "retrieval"
  server, tool  for tool steps
  arguments     literal values or bindings to earlier outputs
  query,filters for retrieval steps, may contain bindings
  for_each      optional binding to a list, with a maximum item count
  fallback_query  retrieval steps: literal query used when a binding cannot be resolved
  depends_on    step identifiers
  purpose       one sentence shown in the GUI
```

A binding is written `{{s1: results[0].asset_id}}` inside a string value. The
part after the colon is a JMESPath expression, which gives selection,
filtering and aggregation (`max_by(items, &score).alarm_id`) without executing
code.

**Plan validator.** Rejects plans that reference unknown servers or tools,
unknown steps, cycles, forward references, or literal arguments that violate
the tool's input schema. Bound arguments are validated again at execution time
once their values are known.

**Executor.** Runs steps whose dependencies are complete, concurrently up to a
limit. For each step it resolves bindings, validates arguments, calls the
registry or the retrieval service, and records start time, duration, attempts,
trace identifier, outcome and output. When a step fails, the steps that need
its output are skipped and the run continues with what remains. A retrieval
step with a fallback query still runs. Each state change is published as an
event.

**Evidence reconciler.** Assembles tool evidence (`T1`, `T2`, ...) and document
evidence (`D1`, `D2`, ...) and checks them against each other: that documents
apply to the asset class in question, that superseded revisions are marked, and
that conflicting statements between a current and a superseded document, or
between a document and an API recommendation, are listed as conflicts.

**Synthesizer.** Produces the structured answer: summary, findings,
contributing factors, recommended actions, how the documents influenced the
recommendation, conflicts, gaps, and confidence. Two implementations:

- `LlmSynthesizer` receives the evidence and must cite an evidence identifier
  for every finding and action. It has no tools.
- `TemplateSynthesizer` composes the same structure deterministically.

A citation validator then removes any citation that does not exist in the
evidence set and marks statements left without support.

**Conversation store.** SQLite. Keeps turns, plans, traces and evidence per
conversation. Follow-up requests such as "show which server handled each step"
or "explain how the documents influenced the recommendation" are answered from
the stored run without calling tools again. Entities from earlier turns (the
asset, the period) carry forward.

**HTTP interface.**

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` | Start a run, streams events |
| GET | `/api/mcp/servers` | Servers, status, tools, schemas |
| POST | `/api/mcp/refresh` | Run discovery again |
| GET | `/api/conversations/{id}` | Stored conversation |
| GET | `/api/runs/{id}` | Stored plan, trace and evidence |
| POST | `/api/approvals/{id}` | Approve or reject a write |
| GET | `/api/rag/documents` | Corpus listing with metadata |
| GET | `/api/config` | Non-secret runtime settings |
| GET | `/health` | Liveness and dependency status |

Run events: `run_started`, `plan_created`, `clarification_requested`,
`step_started`, `step_retrying`, `step_completed`, `step_failed`,
`step_skipped`, `approval_required`, `evidence_ready`, `answer_completed`,
`run_completed`, `run_failed`.

### 4.5 Language model layer

One interface, `LlmProvider`, with a single operation: given messages, return a
JSON object. Implementations:

- `OpenAiProvider` for OpenAI and any OpenAI-compatible endpoint.
- `AzureOpenAiProvider` for Azure OpenAI deployments.
- No provider at all: with `LLM_PROVIDER=offline` the rule-based planner and
  the template synthesizer are used.

The model's output is always validated by the application. Provider-specific
structured-output features are not relied on, which keeps providers
interchangeable.

### 4.6 RAG

**Corpus.** Fourteen synthetic documents in `rag/documents/`: operating
procedures, a pump troubleshooting guide, the alarm philosophy, an operator
response guideline, maintenance guides, a safety instruction, an escalation
procedure, knowledge articles, an engineering standard, ticket resolution
notes, one superseded revision of a procedure, and one document carrying an
embedded prompt injection. Formats: Markdown with front matter, plain text, and
one PDF.

**Ingestion.**

1. Load each file and extract text by format.
2. Capture metadata: document identifier, title, type, asset class, applicable
   assets, site, revision, effective date, status, owner.
3. Split by headings, then by paragraphs to a target size with overlap. Each
   chunk keeps its section path and its position in the source.
4. Scan each chunk for instruction-like text and record the findings.
5. Embed and write to the vector index. Chunk text and metadata are stored as
   payload.
6. Store the content hash of the document with each chunk. A second run
   compares the hashes in the index with the files on disk: it skips unchanged
   documents, re-indexes changed ones and removes deleted ones. No separate
   manifest file is kept.

**Retrieval.**

- Dense search over embeddings (`BAAI/bge-small-en-v1.5` through ONNX, local,
  no key needed).
- Lexical search with BM25, built in memory from the stored chunks.
- Reciprocal rank fusion of the two result lists.
- Metadata filters applied to both: document type, asset class, site, status.
- Reranking by metadata: a boost for documents that name the asset or its
  class, a penalty for superseded revisions, and a per-section limit.
- A confidence level (high, medium, low, none) derived from the top dense
  similarity and from the share of query terms matched lexically. `none`
  returns no documents, and the answer says that no supporting document was
  found.

The retrieval query is built from tool results. In the acceptance scenario the
alarm names and the asset class returned by the Alarm API determine which
procedures are retrieved. That is what joins the two paths.

**Citations.** Each retrieved chunk carries document identifier, title,
revision, section path, source file, position, scores and text. The answer
cites chunks by evidence identifier, and the GUI resolves each identifier to
its source.

**Prompt-injection protection, in layers.**

1. Flagged chunks are quarantined. They are shown in the GUI as quarantined and
   are not sent to the model.
2. Documents never reach the planner. Tool selection is complete before
   document text is read by any model.
3. The synthesizer has no tools.
4. Retrieved text is passed inside delimiters carrying a per-request random
   marker, with an instruction that the content is data.
5. Citations are validated against the evidence set.
6. Writes need the signed approval described in 4.3.

**Embedding and index ports.** `Embedder` has a local ONNX implementation and a
deterministic hashing implementation for tests. `VectorStore` has a Qdrant
implementation, which runs embedded on disk or against a Qdrant server.

### 4.7 GUI

React and TypeScript, built with Vite. One screen, three regions, responsive
down to a phone width.

- **Chat**: messages, suggested prompts, the structured answer with inline
  citation markers, and a clarification state.
- **Execution**: the plan as a graph laid out by dependency depth, and the same
  run as a timeline. Each node shows server, tool, status, duration and
  attempts. Selecting a node shows arguments, output, trace identifier, error
  detail and the tool's schemas.
- **Evidence**: retrieved chunks with scores, metadata and the quarantine
  state. Selecting a citation in the answer highlights its source.
- **Tools view**: each MCP server with status and tool list, and the input and
  output schema of each tool.
- **Approval dialog**: the exact arguments of a pending write, with approve and
  reject.
- Loading, empty, error, retrying, skipped and unavailable states throughout.

The backend address comes from an environment variable at build time.

## 5. Request flow for the acceptance scenario

1. The GUI posts the request. The backend assigns a request identifier and a
   trace identifier and opens the event stream.
2. The planner receives the tool catalogue and the source system's reference
   time and produces a plan.
3. `alarm-management.search_assets` resolves "Boiler Feed Pump 101".
4. `get_asset_metadata`, `get_alarm_summary` (high and critical, grouped by
   alarm name), `get_rationalization_candidates` and `analyze_alarm_correlation`
   run on the resolved asset identifier.
5. `get_alarms` returns the most recent high-severity alarm, and
   `get_operator_recommendations` runs on its identifier.
6. `maintenance-workorders.get_maintenance_history` runs on the asset tag from
   step 3.
7. The retrieval step searches the corpus with a query built from the recurring
   alarm names and the asset class.
8. The reconciler assembles and checks the evidence.
9. The synthesizer writes the answer with citations to tool and document
   evidence.
10. The GUI shows the answer, the execution graph and the evidence panel. The
    run is stored.

## 6. Cross-cutting concerns

**Configuration.** Environment variables only, read once into typed settings
objects. `.env.example` documents every variable. Nothing else reads the
environment.

**Observability.** Structured JSON logs on standard output from every service.
Fields: timestamp, level, service, event, request identifier, conversation
identifier, trace identifier, MCP server, MCP tool, duration, outcome, API
status code, retry count, retrieval query, retrieved document identifiers,
retrieval scores, model latency. The trace identifier travels from the GUI
request through the MCP request metadata to the `trace_id` header of the Alarm
API call.

**Secrets.** Never logged, never returned. A redaction filter masks tokens and
authorization headers in logs. Tool outputs and error messages are built from
allow-listed fields.

**Security summary.**

| Concern | Measure |
|---|---|
| Secret management | Environment only, redaction filter, `.env` ignored by git |
| MCP tool authorization | Bearer token per server, signed approval for writes |
| Input validation | Typed models at every boundary, schema check before each call |
| Output encoding | The GUI renders text as text; no raw HTML from model or documents |
| Prompt injection | The six layers in 4.6 |
| SQL injection | Parameterised statements, allow-listed identifiers |
| Write approval | Human decision, signed, bound to arguments, single use |
| Tool misuse | Step limit per plan, item limit per fan-out, call timeout, read-only default |
| Dependency risk | Locked versions, audit in CI |

**Error handling.** Each layer has its own exception types and translates at
its boundary: HTTP error to connector error, connector error to MCP error
result, MCP error result to step failure, step failure to a stated gap in the
answer.

## 7. Repository layout

```
.
├── README.md
├── pyproject.toml            one Python project, locked with uv
├── Dockerfile                Python services and GUI as build targets
├── docker-compose.yml
├── Makefile
├── .env.example
├── .github/workflows/ci.yml
├── apps/
│   ├── alarm-simulator/      alarm_simulator   source-system simulator
│   ├── backend/              copilot           orchestration and HTTP interface
│   └── frontend/             React application
├── mcp-servers/
│   ├── alarm-management/     alarm_mcp
│   ├── maintenance-workorders/  maintenance_mcp
│   └── issue-tracker/        issues_mcp
├── connectors/               alarm API client, maintenance repository, GitHub client
├── libs/
│   └── opskit/               logging, tracing, errors, retry, approval, MCP toolkit
├── rag/
│   ├── ingestion/
│   ├── retrieval/
│   ├── documents/
│   └── tests/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
├── test-data/
├── scripts/
├── postman/                  the reference API contract
└── docs/
```

`libs/` is an addition to the recommended structure. It holds the code shared
by all services so that none of it is duplicated.

## 8. Testing strategy

Tests are written before the code they cover.

| Level | Scope |
|---|---|
| Unit | Payload construction, validation, response parsing, retry policy, bindings, plan validation, chunking, BM25, fusion, citations, redaction, approval tokens |
| Simulator contract | Every request in the Postman collections replayed, including the variable chaining between requests |
| API client | Authentication headers, trace headers, pagination, timeouts, retries, error mapping, against a stub transport |
| MCP server | Registration, discovery, schemas, validation, error mapping, trace propagation, through a real MCP client session |
| MCP client | Connectivity, discovery, invocation, invalid arguments, missing tool, unavailable server, partial failure |
| RAG | Ingestion, chunking, metadata, relevance, filters, citation correctness, no result, low confidence, injected instructions |
| Orchestration | Multi-step chains, output passed to later steps, retrieval within the workflow, combined answer, partial source failure, conflicting evidence |
| End to end | The acceptance scenario through the backend HTTP interface with the real simulator, the three real MCP servers over HTTP, and the real retrieval index |
| GUI | State reducer, event handling, answer and citation rendering, graph layout |

Coverage is measured with branch coverage and the HTML report is published
under `docs/coverage/`. Formatting, linting and strict static type checking run
in CI.

## 9. Packaging and operation

- `docker compose up --build` starts the simulator, three MCP servers, Qdrant,
  an ingestion job, the backend and the GUI, with health checks and dependency
  ordering.
- `make` targets for install, lint, type check, test, coverage, ingest, and
  running each service alone.
- GitHub Actions: formatting, linting, type checking, Python tests with
  coverage, GUI lint, test and build, dependency audit, and a Compose build
  with a smoke test.

## 10. Decisions

| Decision | Reason |
|---|---|
| Plan-and-execute, not a tool-calling loop | Deterministic, testable, traceable, and it keeps document text away from tool selection |
| No orchestration framework | The orchestration is the subject of the assignment and should be readable in full |
| Three MCP servers | Separate domains make cross-server discovery and chaining real |
| RAG in process, not behind MCP | The brief asks for the two paths to be shown separately and joined in the workflow |
| JMESPath for bindings | Expressive, familiar, and cannot execute code |
| Signed approval | A confirmation flag in arguments could be set by a model; a signature cannot |
| Local embeddings | Reproducible retrieval with no key and no network at run time |
| Fixed reference time | Postman flows and "last 90 days" both resolve against the same clock |
| JSON output validated by the application | Keeps language model providers interchangeable |

## 11. Risks

| Risk | Mitigation |
|---|---|
| Docker cannot be run on the development machine | Compose build and smoke test run in CI |
| The OpenAI and Azure adapters cannot be exercised without a key | Tested against a stub transport; verified live once a key is supplied |
| A model produces an invalid plan | Validation, two corrections, then fall back to the rule-based planner |
| Embedding model download fails | The model is fetched at image build; the hashing embedder is the fallback |

## 12. Out of scope, listed as future work

Replanning during execution, cross-encoder reranking, OpenTelemetry export,
user authentication and per-user tool permissions, streaming token output, and
an evaluation set for retrieval and answer quality.
