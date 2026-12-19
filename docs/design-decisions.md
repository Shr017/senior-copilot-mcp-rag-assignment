# Design Decisions

Each decision below states what was chosen, what else was considered, and why.

## 1. Plan-and-execute, not a free-running tool-calling loop

**Chosen.** A planner produces a complete plan as data: a graph of tool steps
and retrieval steps with bindings between them. A validator checks it. An
executor runs it. A synthesizer writes the answer from the results.

**Considered.** (a) A tool-calling loop in which a language model picks one
tool at a time until it decides to stop. (b) An orchestration framework.

**Why.**

- *Testable.* The same executor runs a plan from a language model or from
  rules, so the end-to-end test is deterministic and needs no model.
- *Traceable.* The plan is the execution graph the GUI shows. Nothing has to
  be reconstructed after the fact.
- *Safe against retrieved text.* In a loop, a retrieved document becomes part
  of the context that chooses the next tool. Here tool selection is finished
  before any document is read by a model.
- *Readable.* The orchestration is the subject of this assignment. Without a
  framework, all of it is in about a dozen modules that can be read in full.

**Cost.** A static plan cannot react to what a step returns beyond what the
bindings express. JMESPath bindings (`max_by`, filters, slices) and `for_each`
cover the cases needed here. Re-planning during execution is listed as future
work.

## 2. Two planners and two synthesizers behind one interface each

**Chosen.** `Planner` has `LlmPlanner` and `RuleBasedPlanner`. `Synthesizer`
has `LlmSynthesizer` and `TemplateSynthesizer`. A `FallbackPlanner` uses the
rule-based planner when the model fails, and the model synthesizer falls back
to templates.

**Why.** The system must work without a key (tests, CI, a demonstration
without network) and must not fail in front of a user because a provider is
down. It also makes the language model replaceable in fact, not only in name:
the offline implementations prove that nothing outside the two ports depends
on a model.

**Not a hard-coded sequence.** The rule-based planner is parameterised by what
the request names (asset, period, severity, site, unit, KPI) and its playbooks
serve any asset or scope. It handles six kinds of request (investigation, KPI
calculation, prioritisation and escalation, flood analysis, rationalization
review, procedure lookup) and three kinds of follow-up. A request outside them
is searched for in the documents or answered with a clarification.

## 3. Three MCP servers, split by source system

**Chosen.** `alarm-management` (Alarm API), `maintenance-workorders` (SQLite),
`issue-tracker` (GitHub or local store).

**Considered.** One server exposing everything.

**Why.** One server per source system gives each its own credentials, its own
failure domain and its own deployment. It also makes cross-server discovery
and chaining real: the acceptance scenario resolves an asset on one server and
passes its plant tag to another. The cost of three servers is kept low by the
shared toolkit.

## 4. One toolkit for all MCP servers, on the SDK's low-level server

**Chosen.** `opskit.mcpkit`: a `ToolSpec` record per tool (name, description,
input model, output model, handler, read-only or write) and an
`McpToolServer` that implements `tools/list` and `tools/call` once.

**Considered.** The SDK's decorator-based high-level server.

**Why.** The low-level server lets the toolkit control the complete result of a
call. Every tool on every server therefore validates input before the handler,
validates output after it, maps failures to the same error body with a
machine-readable code and a `retryable` flag, returns the same execution
metadata, checks approvals the same way, and logs the same line. With
decorators these would be conventions each tool author must remember.

## 5. Writes need a signed human approval

**Chosen.** A write tool requires an `approval` argument: a token binding the
tool name, a SHA-256 hash of the exact arguments, an expiry and a single-use
nonce, signed with HMAC-SHA256. The backend's approval service issues it only
when a person approves the pending write in the GUI. The MCP server verifies
it before the handler runs.

**Considered.** A `confirmed: true` argument, or a check in the copilot only.

**Why.** A flag in the arguments can be set by whoever writes the arguments,
including a model following an instruction hidden in a document. A check in
the copilot does not protect the server from another client. A signature the
model cannot produce does both. Binding the arguments means the approval of
one issue cannot be used to file a different one; the nonce means it cannot be
used twice. The validator additionally rejects a plan that tries to supply an
`approval` value, or to repeat a write tool for each element of a list.

The approval request a person sees may wait for minutes; the token is signed
only at the moment of approval and is valid for 60 seconds. The request is
recorded as `executing` before the write is sent, so a second click, a retry
or a restart can never send the same write twice.

## 6. RAG in process, not behind MCP

**Chosen.** Retrieval is a service inside the backend, behind a
`DocumentRetriever` port.

**Considered.** Exposing knowledge search as a fourth MCP server, which the
brief lists as an option.

**Why.** The brief asks for the MCP path and the RAG path to be shown
separately and to meet in one workflow. Keeping retrieval in process also lets
retrieval steps carry richer results (scores, quarantined passages, confidence)
than a tool result would. The two paths meet in the plan: the retrieval query
is built from tool outputs, and the evidence reconciler combines both.

## 7. Hybrid retrieval with a confidence level

**Chosen.** Dense search and BM25, fused by reciprocal rank, reranked by
document metadata, with a confidence derived from two independent signals.

**Why.** Plant documents are full of exact tokens, such as `BFP-101`,
`0.5 bar` and alarm names, that lexical search matches and embeddings blur.
Embeddings match paraphrases that lexical search misses. Reciprocal rank
fusion needs no score calibration. The confidence level exists because the
most dangerous retrieval failure is returning the nearest unrelated passage as
if it were support; requiring both a similarity floor and term coverage makes
`none` a real outcome.

## 8. Local embeddings

**Chosen.** `bge-small-en-v1.5` through ONNX, fetched at image build.

**Considered.** A hosted embedding API.

**Why.** Retrieval is then reproducible, free, works offline, and sends no
plant documents to a third party. The `Embedder` port leaves room for a hosted
model.

## 9. The source system's clock is the reference time

**Chosen.** The copilot asks the alarm system for its reference time through
MCP and resolves "the last 90 days" against it.

**Why.** The Postman collections use fixed dates in 2026. With the wall clock,
relative periods would fall outside the simulator's data. More generally, a
question about recent alarms should be answered in the time frame of the
system that holds the alarms. If the clock cannot be read the copilot's own
clock is used and the plan says so in its assumptions.

## 10. JMESPath for bindings

**Chosen.** `{{step_id: jmespath-expression}}`.

**Considered.** Simple dotted paths; a template language.

**Why.** Passing "the alarm with the highest score" to the next tool needs
filtering and aggregation, which dotted paths lack. JMESPath has them, is
widely known, and cannot execute code, so a plan from a model remains data.

## 11. JSON validated by the application

**Chosen.** Providers are asked for a JSON object. The application parses it
into pydantic models and validates it against tool schemas and evidence.

**Considered.** Provider-specific strict structured output.

**Why.** Tool arguments in a plan are free-form objects, which strict schemas
cannot describe, and such features differ between OpenAI, Azure OpenAI and
compatible endpoints. Validation in the application is needed in any case,
because a schema-valid plan can still name a tool that does not exist.

## 12. Stateless MCP servers, one connection per call

**Chosen.** Servers run streamable HTTP in stateless mode with JSON responses.
The registry opens a short-lived connection for each call.

**Why.** No session lives in a server, so a server can restart without the
copilot noticing. The cost is a handshake per call: one tool call is three
HTTP requests (`initialize`, the `initialized` notification, `tools/call`),
a few milliseconds on a local network. A connection pool is listed as future
work. Scaling a server out is possible for read tools as it stands; a server
with write tools keeps its record of spent approval tokens in memory, so its
replicas would first have to share that record.

## 13. A run executes outside the HTTP request

**Chosen.** `POST /api/chat` starts the run in the application's task group and
streams its events from a queue.

**Why.** A browser that disconnects must not cancel a run halfway and leave a
write approval or a trace in an undefined state. The run finishes and is
stored either way.

## 14. Runs stored as documents in SQLite

**Chosen.** One row per run with the run record as JSON, plus the columns used
for lookup.

**Why.** A run is written once, read whole, and never queried by its inner
fields. Its shape follows the domain models. Normalised tables would add
migrations without adding a query anyone needs.

## 15. One Python project, one image

**Chosen.** A single `pyproject.toml` and lock file for all Python services,
and one image whose command selects the service.

**Considered.** A package and an image per service.

**Why.** Five services share the toolkit and connectors and are released
together. One lock file means one set of versions to audit, and one image
means one build. The package boundaries are kept by imports, which the
structure of `apps/`, `mcp-servers/`, `connectors/`, `libs/` and `rag/` makes
visible. Splitting later is mechanical.

## 16. Repository structure

The layout follows the structure required by the submission guidelines, with
two additions: `libs/opskit` for code shared by every service, and
`apps/alarm-simulator` for the source-system simulator the brief asks the
candidate to build.
