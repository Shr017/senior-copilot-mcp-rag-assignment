# Multi-MCP Enterprise Operations Copilot

A copilot for plant operations that answers a question in plain language by
discovering and chaining tools across three MCP servers, retrieving the
applicable procedures through document RAG, and combining both into one
answer in which every statement cites its evidence.

> **Selected use case:** Multi-MCP Enterprise Operations Copilot
> (Senior Software Engineer, Copilot Integration assignment).

**Demo video (up to 10 minutes):** _link to be added_ &nbsp;|&nbsp;
**Screenshots:** [docs/screenshots](docs/screenshots) &nbsp;|&nbsp;
**Demo script:** [docs/demo-script.md](docs/demo-script.md)

```
"Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the last 90 days,
 identify likely contributing factors, retrieve the relevant operating procedure, and provide
 recommended actions with source evidence."

  -> 8 tool calls on 2 MCP servers, chained by passing outputs forward
  -> 6 passages retrieved with a query built from the alarm names the tools returned
  -> an answer whose findings cite tool evidence (T1..T8) and whose actions cite documents (D1..D6)
```

## Contents

1. [Main capabilities](#1-main-capabilities)
2. [Architecture summary](#2-architecture-summary)
3. [Technology stack](#3-technology-stack)
4. [Quick start](#4-quick-start)
5. [MCP servers and tools](#5-mcp-servers-and-tools)
6. [RAG corpus and ingestion](#6-rag-corpus-and-ingestion)
7. [Configuration](#7-configuration)
8. [Build, run and test commands](#8-build-run-and-test-commands)
9. [Sample interactions](#9-sample-interactions)
10. [Failure and degraded scenarios](#10-failure-and-degraded-scenarios)
11. [Security](#11-security)
12. [Repository structure](#12-repository-structure)
13. [Assumptions](#13-assumptions)
14. [Known limitations](#14-known-limitations)
15. [Documentation index](#15-documentation-index)

## 1. Main capabilities

| Requirement | How it is met |
|---|---|
| Natural-language requests | Chat GUI and `POST /api/chat` |
| Intent detection and planning | A planner turns the request into a validated plan: a graph of tool and retrieval steps. A language model writes it, or deterministic rules when no model is configured |
| MCP tool discovery | The registry lists the tools of every configured server with their input and output schemas; the GUI shows them |
| Schema-aware invocation | Arguments are checked against the discovered input schema before the call; results against the output schema after it |
| Multi-step, cross-server chaining | Plan bindings such as `{{asset: results[0].tag}}` pass one tool's output into the next, across servers |
| Document RAG in the same workflow | A retrieval step is part of the plan; its query is built from tool outputs |
| Grounded answer with citations | Every statement cites evidence identifiers; citations are verified against the evidence gathered |
| Tool and source traceability | Execution graph and timeline, per step: server, tool, arguments, output, attempts, duration, trace id |
| Failure handling | Timeouts, retries, invalid arguments, unavailable tools and servers, partial results, all shown in the GUI |
| Write operations | Drafted freely; executed only with a signed approval issued after a person approves |
| Context retention | Follow-up questions reuse the asset and are answered from the stored run where possible |
| Tests and packaging | Unit, MCP, RAG, orchestration, integration and end-to-end tests; Dockerfile, Compose, CI |

## 2. Architecture summary

![Architecture](docs/architecture-diagram.png)

Two paths leave the copilot backend and meet again in the answer:

- **MCP path:** tool registry (MCP client) to three MCP servers to their source
  systems. The backend never calls the Alarm API, the maintenance database or
  GitHub directly.
- **RAG path:** ingestion pipeline to retrieval index to retrieval service.

The orchestration is plan-and-execute. The planner produces the whole plan as
data, the validator checks it against the discovered tool schemas, the
executor runs it, the reconciler turns results into evidence, and the
synthesizer writes the answer from that evidence only. Because tools are
chosen before any document is read by a model, text hidden in a document
cannot trigger a tool call.

Full description: [docs/architecture.md](docs/architecture.md). Reasons for
each choice: [docs/design-decisions.md](docs/design-decisions.md).

## 3. Technology stack

| Area | Choice |
|---|---|
| Language | Python 3.12, fully type-hinted, `mypy --strict` |
| MCP | Official `mcp` Python SDK 2.3: low-level server, streamable HTTP and stdio transports, MCP client |
| Backend and simulator | FastAPI, uvicorn, pydantic 2, httpx |
| Orchestration | Own plan-and-execute implementation; JMESPath for bindings; no orchestration framework |
| Language model | OpenAI or Azure OpenAI through one port; offline mode needs none |
| Retrieval | Qdrant, `fastembed` (`BAAI/bge-small-en-v1.5`, local ONNX), own BM25, reciprocal rank fusion |
| Persistence | SQLite (runs, approvals, maintenance mock) |
| GUI | React 19, TypeScript, Vite; no UI framework |
| Tooling | uv, ruff, mypy, pytest, coverage; ESLint, Prettier, Vitest; Docker, GitHub Actions |

## 4. Quick start

### Option A: Docker Compose

```bash
docker compose up --build
```

Then open <http://localhost:3000>. Every setting has a default that works for
a local demonstration, so no `.env` file is needed. The stack starts the Alarm
API simulator, three MCP servers, Qdrant, the backend and the GUI, in
dependency order, each with a health check. The backend ingests the document
corpus on its first start. Check the composed system from the host:

```bash
python scripts/smoke_test.py http://127.0.0.1:8080
```

### Option B: without Docker

Requires [uv](https://docs.astral.sh/uv/) and Node 24.

```bash
uv sync                                 # Python dependencies
uv run python scripts/run_local.py      # simulator, 3 MCP servers, backend
```

In a second terminal:

```bash
cd apps/frontend
npm ci
npm run dev                             # GUI on http://localhost:5173
```

`run_local.py` starts each service as a child process, waits for each health
check, and stops everything on Ctrl+C. The first start downloads the embedding
model (about 70 MB) and builds the index under `data/`.

### What to try first

Paste the acceptance request from the top of this page, or click one of the
suggested prompts. Then ask the follow-ups:

- `Show which MCP server and tool handled each step`
- `Explain how the document evidence influenced the final recommendation`

### The GUI at a glance

![The acceptance request answered: the cited answer, the execution graph and the evidence panel](docs/screenshots/01-investigation-graph.png)

| | |
|---|---|
| ![A write waiting for approval, with its exact arguments](docs/screenshots/09-approval-required.png) | ![A source system failure: one step failed after a retry, the answer names the gap](docs/screenshots/11-source-failure-partial-answer.png) |
| A write is never sent without a decision. The request shows the exact arguments. | A source failure is retried, then reported; the other steps complete and the answer states the gap. |
| ![Servers and tools discovered at run time](docs/screenshots/06-mcp-discovery.png) | ![A passage with injected instructions, withheld](docs/screenshots/13-prompt-injection-withheld.png) |
| Tools are discovered at run time, with their schemas and what each may do. | A passage carrying injected instructions is withheld and cannot be cited. |

The GUI has a light and a dark theme. It follows the operating system until
the switch in the header is used, and remembers the choice. Its two typefaces
are bundled with the application, so it makes no request to a font service.

![The same investigation in the dark theme](docs/screenshots/15-dark-theme.png)

All fifteen screens are described in
[docs/screenshots](docs/screenshots/README.md).

## 5. MCP servers and tools

Three servers, 23 tools. Each server is independently runnable and testable.

| Server | Port | Source system | Tools |
|---|---|---|---|
| `alarm-management` | 9000 | Alarm Management API | `get_system_status`, `search_assets`, `get_asset_metadata`, `get_alarms`, `get_alarm_details`, `get_alarm_summary`, `get_alarm_trends`, `analyze_alarm_correlation`, `analyze_alarm_flood`, `get_rationalization_candidates`, `score_alarm_priority`, `get_operator_recommendations`, `generate_kpi_calculation`, `execute_kpi_calculation`, `get_kpi_definitions` |
| `maintenance-workorders` | 9001 | Maintenance database (SQLite) | `get_maintenance_history`, `search_work_orders`, `get_work_order`, `draft_work_order`, `create_work_order` (write) |
| `issue-tracker` | 9002 | GitHub Issues, or a local store | `draft_issue`, `search_issues`, `create_issue` (write) |

Every tool has a typed input and output schema generated from pydantic models,
validates its input before the handler runs and its output after, maps
source-system failures to a machine-readable error code with a `retryable`
flag, propagates trace metadata, and never returns or logs a secret. Schemas,
error behaviour, timeouts and a real example call for every tool are in
[docs/mcp-tool-catalog.md](docs/mcp-tool-catalog.md), which is generated from
the live servers.

### Starting an MCP server independently

```bash
# Streamable HTTP, as used by the copilot
ALARM_API_BASE_URL=http://127.0.0.1:8000 ALARM_API_TOKEN=demo-token \
ALARM_MCP_AUTH_TOKEN=my-token uv run python -m alarm_mcp

# stdio, for an MCP host or the MCP inspector
uv run python -m alarm_mcp --transport stdio

# The other two servers
APPROVAL_SIGNING_KEY=a-long-random-value MAINTENANCE_MCP_AUTH_TOKEN=my-token \
uv run python -m maintenance_mcp
APPROVAL_SIGNING_KEY=a-long-random-value ISSUES_MCP_AUTH_TOKEN=my-token \
uv run python -m issues_mcp
```

Each serves MCP at `/mcp` (bearer token required) and an open `/health`. On
Windows PowerShell set the variables with `$env:NAME = "value"` first.

The Alarm API simulator starts with `uv run python -m alarm_simulator`
(port 8000, token `demo-token`, interactive documentation at `/docs`).

## 6. RAG corpus and ingestion

**Corpus.** Fourteen synthetic plant documents in [`rag/documents`](rag/documents):
operating procedures (one current, one superseded revision with different
limits), troubleshooting guides, the alarm philosophy, an operator response
guideline, maintenance guides, a safety instruction (PDF), an escalation
procedure, a knowledge article, an engineering standard, ticket resolution
notes (plain text), and a vendor bulletin that contains an embedded prompt
injection. Their limits, alarm names and asset tags agree with the simulator's
data.

**Ingestion.** Text extraction by format, heading-aware chunking with section
path and line numbers, a scan of every chunk for instruction-like text,
embedding, and upsert into Qdrant. Ingestion is incremental: unchanged
documents are skipped.

```bash
uv run python -m rag.ingestion            # build or refresh the index
uv run python -m rag.ingestion --rebuild  # drop and rebuild
```

The backend also runs it at start-up, so the command is needed only to refresh
an index while the backend is stopped, or against a Qdrant server.

**Retrieval.** Dense search and BM25 under the same metadata filters,
reciprocal rank fusion, metadata reranking, and a confidence level. When
confidence is `none` no passage is returned and the answer says so.

Details, example chunks and citations: [docs/rag-design.md](docs/rag-design.md).

## 7. Configuration

All configuration is by environment variable. [`.env.example`](.env.example)
lists every variable with a placeholder. Nothing secret is committed, and
`.env` is ignored by git.

| Variable | Purpose | Default |
|---|---|---|
| `ALARM_API_BASE_URL`, `ALARM_API_TOKEN` | Where the alarm server finds the Alarm API | `http://127.0.0.1:8000`, none |
| `ALARM_API_TIMEOUT_SECONDS`, `ALARM_API_MAX_ATTEMPTS` | Timeout and retry of API calls | 10, 3 |
| `ALARM_MCP_URL`, `MAINTENANCE_MCP_URL`, `ISSUES_MCP_URL` | Where the copilot finds each MCP server | local ports 9000 to 9002 |
| `ALARM_MCP_AUTH_TOKEN`, `MAINTENANCE_MCP_AUTH_TOKEN`, `ISSUES_MCP_AUTH_TOKEN` | Bearer token each server demands | none |
| `APPROVAL_SIGNING_KEY` | Key for signing write approvals, shared by backend and servers | none |
| `LLM_PROVIDER` | `offline`, `openai` or `azure` | `offline` |
| `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` | Model access; on Azure `LLM_MODEL` is the deployment name | none |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_VERSION` | Azure OpenAI resource | none, `2024-10-21` |
| `VECTOR_STORE_URL` / `VECTOR_STORE_PATH` | Qdrant server, or embedded index directory | embedded at `data/qdrant` |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL` | `fastembed` or `hashing` | `fastembed`, `BAAI/bge-small-en-v1.5` |
| `DOCUMENT_PATH` | Corpus directory | `rag/documents` |
| `GITHUB_TOKEN`, `GITHUB_REPOSITORY` | File real GitHub issues; empty uses the local store | empty |
| `REFERENCE_TIME` | The simulator's "now" | `2026-07-01T00:00:00Z` |
| `LOG_LEVEL` | Logging threshold | `INFO` |

**Using a language model.** Offline mode is the default and needs no key. To
use OpenAI:

```bash
LLM_PROVIDER=openai
LLM_API_KEY=<your key>
LLM_MODEL=<a chat model that supports JSON output>
```

To use Azure OpenAI:

```bash
LLM_PROVIDER=azure
LLM_API_KEY=<your key>
LLM_MODEL=<your deployment name>
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com
```

The header of the GUI shows which mode is active. If the model fails or
returns an invalid plan, the copilot falls back to the rule-based planner and
the template synthesizer, and says so in the answer.

MCP servers are declared in
[`apps/backend/config/mcp_servers.json`](apps/backend/config/mcp_servers.json).
Adding a server is one entry there; no code changes.

## 8. Build, run and test commands

`make help` lists every command. The essentials:

| Task | Command |
|---|---|
| Install | `uv sync` and `cd apps/frontend && npm ci` |
| Run everything locally | `uv run python scripts/run_local.py` |
| Run with Docker | `docker compose up --build` |
| Format and lint | `uv run ruff format --check . && uv run ruff check .` |
| Static analysis | `uv run mypy` |
| All Python tests | `uv run pytest` |
| Unit tests | `uv run pytest tests/unit` |
| MCP server and client tests | `uv run pytest tests/unit/mcp_servers tests/unit/copilot/test_registry.py tests/unit/opskit` |
| RAG tests | `uv run pytest rag/tests` |
| Orchestration tests | `uv run pytest tests/unit/copilot` |
| Integration tests | `uv run pytest tests/integration` |
| End-to-end tests | `uv run pytest tests/e2e` |
| RAG tests with the real embedding model | `uv run pytest rag/tests -m model` |
| Coverage report | `make coverage` (HTML in `docs/coverage/html`) |
| GUI lint, types, tests, build | `cd apps/frontend && npm run lint && npm run typecheck && npm test -- --run && npm run build` |
| Postman collections against the simulator | `sh scripts/run_postman.sh http://127.0.0.1:8000` |
| Smoke test of a running system | `uv run python scripts/smoke_test.py http://127.0.0.1:8080` |
| Dependency audit | `uv run pip-audit` and `cd apps/frontend && npm audit --omit=dev` |

**Test suite.** The Python suite runs without network access and without a
model key. The end-to-end test in
[`tests/e2e/test_acceptance_scenario.py`](tests/e2e/test_acceptance_scenario.py)
sends the acceptance request through the backend's HTTP interface with the
real simulator, the three real MCP servers and the real corpus, and has one
assertion block per numbered requirement of the acceptance scenario.
[`tests/e2e/test_http_stack.py`](tests/e2e/test_http_stack.py) repeats it over
real HTTP sockets with bearer authentication. The MCP servers are never
mocked: server tests drive real tools through a real MCP client.

Coverage summary: [docs/coverage/README.md](docs/coverage/README.md).

## 9. Sample interactions

Each of these works in offline mode. Longer transcripts are in
[docs/demo-script.md](docs/demo-script.md).

**Investigate an asset** (the acceptance scenario)

> Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the
> last 90 days, identify likely contributing factors, retrieve the relevant
> operating procedure, and provide recommended actions with source evidence.

The copilot resolves the asset, reads its metadata, summarises its alarms,
checks the trend, finds correlated alarms, takes the latest alarm and asks for
operator recommendations, reads the maintenance history from the second
server, and retrieves procedures with a query built from the alarm names.
The answer (abridged):

- **Finding:** 44 high and critical alarms between 2026-04-02 and 2026-07-01;
  most frequent: Low Suction Pressure (22), High Bearing Temperature (11),
  High Vibration (9). `[T3]`
- **Contributing factor:** Low Suction Pressure was followed by High Vibration
  9 times, on average 6.2 minutes later. `[T5]`
- **Contributing factor:** Preventive task "Suction strainer cleaning" is 81
  days overdue. `[T7]`
- **Recommended action:** SOP-BFP-001 rev C, 4.2: if High Vibration follows
  Low Suction Pressure within 10 minutes, treat the pump as cavitating and
  change over to BFP-102 at once. `[D5]`
- **Conflict:** SOP-BFP-001 was also retrieved in superseded revision B;
  revision C is authoritative.

**Prepare a GitHub issue**

> Find recurring alarms for Boiler Feed Pump 101 and prepare a GitHub issue draft.

Adds a step on the third server, `issue-tracker.draft_issue`, whose arguments
are bound to the alarm summary, the recommendations and the retrieved
citations. Follow with `Yes, create the issue`: the copilot does not file it
but shows an approval request with the exact arguments. Approving it in the
GUI executes the write. The request is stored with the run, so it is still
there, and can still be decided, after the page is reloaded.

**KPI with its guideline**

> Calculate operator response efficiency for SouthPlant over the last 60 days
> and retrieve the applicable operating guideline.

Chains `generate_kpi_calculation` into `execute_kpi_calculation` and retrieves
OPG-ALM-003: efficiency is about 76 percent against a target of 90 percent,
below the 80 percent line at which the guideline requires a supervisor review.

**Prioritise and escalate**

> Identify the highest-priority alarm at EastRefinery, fetch related
> maintenance history, and prepare an escalation summary.

Lists active alarms, scores each one (`for_each`), selects the maximum with
`max_by`, reads its details, recommendations and maintenance history, retrieves
the escalation procedure, and produces an escalation summary draft.

**Other requests**

- `Analyse alarm floods in Unit 2 over the last 60 days`
- `Which alarms are chattering in Unit 4 over the last 90 days?`
- `What does the alarm philosophy say about stale alarms?` (documents only)

## 10. Failure and degraded scenarios

| Scenario | How to reproduce | What happens |
|---|---|---|
| Source system fails | `curl -X POST http://127.0.0.1:8000/admin/faults -H "Authorization: Bearer demo-token" -H "Content-Type: application/json" -d '{"path_prefix": "/alarms/correlation", "mode": "error", "status_code": 503}'` then ask the acceptance question | The step is retried, shown as retrying, then failed with `UPSTREAM_UNAVAILABLE`. The run ends as partial and the answer lists the gap. Clear with `curl -X DELETE .../admin/faults` |
| MCP server down | Stop one server (`docker compose stop maintenance-mcp`) | Its step fails with `TOOL_UNAVAILABLE`, the discovery view shows the server as unavailable, the other steps complete |
| Unknown asset | `Investigate recurring alarms for Reactor Feed Pump 999` | Dependent steps do not run, retrieval uses its fallback query, the answer says no asset matched |
| Poisoned document | `What oil change interval does the vendor bulletin recommend for the BFP-101 bearings?` | The passage carrying the injected instructions is listed as withheld and is never used or cited |
| Nothing relevant | `What is on the cafeteria lunch menu?` | Retrieval confidence `none`; the answer states that no supporting document was found |
| Write without approval | `Yes, create the issue` | The write waits for an explicit decision; rejecting it writes nothing |

All of these are covered by automated tests in
[`tests/integration/test_copilot_workflows.py`](tests/integration/test_copilot_workflows.py).

## 11. Security

| Concern | Measure |
|---|---|
| Secret management | Environment variables only; `.env` git-ignored; `SecretStr` settings; a redaction filter on every log line |
| MCP tool authorization | Bearer token per server; write tools need an HMAC-signed, single-use approval bound to the exact arguments |
| Input validation | Typed models at every boundary; arguments checked against the tool schema before each call |
| Output encoding | The GUI renders all backend and model text as text, never as HTML |
| Prompt injection | Flagged chunks quarantined; documents never reach the planner; the synthesizer has no tools; delimiters with a per-request marker; citation checks |
| Retrieved-document trust boundary | Document text is evidence to quote, never instruction |
| SQL injection | Parameterised statements; sort columns from an allow-list |
| Write-operation approval | No write without a person's decision that the server can verify |
| Tool misuse | Plan step limit, fan-out limit, call timeout; plans validated against discovered schemas |
| Dependency risk | Locked versions (`uv.lock`, `package-lock.json`); audit in CI |

## 12. Repository structure

```
.
├── apps/
│   ├── alarm-simulator/        Alarm Management API simulator (source system)
│   ├── backend/                Copilot: planning, MCP client, execution, synthesis, HTTP API
│   └── frontend/               GUI
├── mcp-servers/
│   ├── alarm-management/       15 tools over the Alarm API
│   ├── maintenance-workorders/ 5 tools over the maintenance database
│   └── issue-tracker/          3 tools over GitHub Issues or a local store
├── connectors/                 Alarm API client, maintenance repository, issue trackers
├── libs/opskit/                Logging, tracing, redaction, retry, approvals, MCP server toolkit
├── rag/
│   ├── ingestion/              Loaders, chunker, injection scanner, pipeline
│   ├── retrieval/              Embedders, vector store, BM25, fusion, reranker, service
│   ├── documents/              The corpus
│   └── tests/
├── tests/
│   ├── unit/  integration/  e2e/  support/
├── postman/                    The reference API contract
├── test-data/                  Example retrieval results
├── scripts/                    Local launcher, smoke test, generators
├── docs/                       Architecture, tool catalogue, RAG design, decisions
├── Dockerfile  docker-compose.yml  Makefile  .env.example
└── .github/workflows/ci.yml
```

This follows the structure required by the submission guidelines, with
`libs/opskit` added for code shared by all services.

## 13. Assumptions

1. The Postman collections define the requests of the Alarm API and only the
   few response fields their scripts read. The response schemas were designed
   for this project and are documented in
   [docs/api-integration.md](docs/api-integration.md).
2. The simulator's data is anchored to `2026-07-01T00:00:00Z`, matching the
   Postman variables. The copilot resolves "the last N days" against the
   alarm system's clock, read through MCP, not the wall clock.
3. A plant tag such as `BFP-101` identifies an asset in both the alarm system
   and the maintenance system.
4. The backend runs behind a trusted network boundary. User authentication is
   out of scope.
5. Document content is synthetic and written for this project.
6. One approval covers exactly one write with exactly the arguments shown.

## 14. Known limitations

The main ones:

- Docker Compose could not be run on the development machine; it is verified
  by the CI job, and the same services were verified as local processes.
- The OpenAI and Azure OpenAI adapters are tested against a stub transport,
  not a live endpoint. Offline mode is fully verified.
- Plans are static: no re-planning during execution.
- The backend HTTP interface has no user authentication.
- Offline answers are accurate and cited, but composed from fixed patterns and
  quotations.

The complete list, with future improvements, is in
[docs/known-limitations.md](docs/known-limitations.md).

## 15. Documentation index

| Document | Content |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Layers, request flow, plan language, failure handling, authentication boundaries, observability |
| [docs/architecture-diagram.png](docs/architecture-diagram.png) | Diagram of the MCP and RAG paths |
| [docs/mcp-tool-catalog.md](docs/mcp-tool-catalog.md) | Every tool: purpose, schemas, authentication, source operation, errors, timeouts, example |
| [docs/rag-design.md](docs/rag-design.md) | Corpus, ingestion, chunking, retrieval, citations, low confidence, injection defences, refresh |
| [docs/api-integration.md](docs/api-integration.md) | Alarm API contract, simulator, connector, error mapping, chaining |
| [docs/design-decisions.md](docs/design-decisions.md) | Decisions and the alternatives rejected |
| [docs/known-limitations.md](docs/known-limitations.md) | Limitations and future improvements |
| [docs/demo-script.md](docs/demo-script.md) | Walk-through for the demo video |
| [docs/specs](docs/specs) | The design specification written before implementation |

## License

MIT. See [LICENSE](LICENSE).

The GUI bundles two typefaces, Instrument Sans and JetBrains Mono, which are
published under the SIL Open Font License 1.1 and are installed from npm
(`@fontsource-variable/instrument-sans`, `@fontsource-variable/jetbrains-mono`).
