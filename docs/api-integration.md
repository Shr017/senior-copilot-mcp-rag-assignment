# API Integration

This document describes the Alarm Management API as the copilot integrates
with it: the contract, how the simulator implements it, how the connector
consumes it, and how the other two source systems are integrated.

The reference contract is the set of Postman collections in `postman/`. The
simulator in `apps/alarm-simulator` implements every request in them, and the
collections are replayed against it in two ways:

- `tests/integration/test_postman_contract.py` replays all three collection
  files in order inside pytest, including the variable chaining between
  requests, and asserts what the Postman test scripts assert.
- `scripts/run_postman.sh <BASE_URL>` runs them with newman, the official
  Postman runner, against a live instance. CI does this in the `api-contract`
  job. Result at the time of writing: 62 requests, 0 failures.

## 1. Conventions

**Authentication.** Every route except `/health` requires
`Authorization: Bearer <token>`. The token is compared in constant time. A
missing or wrong token returns 401 with `WWW-Authenticate: Bearer`.

**Trace metadata.** Three request headers are echoed in the response headers
and in a `meta` object in every body, success or error:

| Header | Meaning | When absent |
|---|---|---|
| `trace_id` | Correlation identifier of the caller | The API generates `trace-<uuid>` |
| `x-client-id` | Calling application | `null` |
| `x-metadata-tag` | Free-form tag | `null` |

`meta` also carries a server-generated `request_id` (also sent as
`x-request-id`) and `generated_at`. Note that the header is literally
`trace_id`, with an underscore. A reverse proxy such as nginx drops headers
with underscores unless told otherwise (`underscores_in_headers on`); the
composed system therefore calls the API directly from the MCP server.

**Errors.** One shape for every non-2xx response:

```json
{"error": {"code": "NOT_FOUND", "message": "Alarm ALM-999999 was not found.", "details": null},
 "meta": {"trace_id": "...", "client_id": null, "metadata_tag": null, "request_id": "..."}}
```

| Status | Code |
|---|---|
| 400 | `BAD_REQUEST` (malformed JSON, too many trend buckets) |
| 401 | `UNAUTHORIZED` |
| 404 | `NOT_FOUND` |
| 422 | `VALIDATION_ERROR`, with `details: [{field, message, type}]` |
| 500 | `INTERNAL_ERROR` |
| 503 | `SERVICE_UNAVAILABLE` |

**Pagination.** `GET /alarms` takes `page` (from 1) and `page_size` (1 to 500)
and returns `pagination: {page, page_size, total_items, total_pages, has_next,
has_previous}`.

**Time.** Timestamps are ISO 8601 UTC. A time range is half open:
`start_time` inclusive, `end_time` exclusive.

**Data clock.** The simulator's dataset is anchored to a reference time,
`2026-07-01T00:00:00Z` by default, which matches the variables in the Postman
collections. `/health` reports it as `reference_time`. The copilot reads it
through MCP and resolves relative periods against it, so "the last 90 days"
always falls inside the data. Setting `SIMULATOR_REFERENCE_TIME=now` moves the
whole dataset to end at the current time.

## 2. Operations

| # | Method and path | Purpose | MCP tool |
|---|---|---|---|
| 1 | `GET /health` | Liveness, reference time, data window | `get_system_status` |
| 2 | `GET /assets/search` | Search assets by name, tag or type | `search_assets` |
| 3 | `GET /assets/{asset_id}/metadata` | Design limits, setpoints, related assets | `get_asset_metadata` |
| 4 | `GET /alarms` | Filtered, sorted, paginated alarms | `get_alarms` |
| 5 | `GET /alarms/{alarm_id}` | One alarm with its recent recurrence | `get_alarm_details` |
| 6 | `POST /alarms/summary` | Grouped counts and KPIs | `get_alarm_summary` |
| 7 | `POST /alarms/trends` | Metrics per time bucket and their direction | `get_alarm_trends` |
| 8 | `POST /alarms/correlation` | Alarm pairs that follow one another | `analyze_alarm_correlation` |
| 9 | `POST /alarms/flood-analysis` | Flood windows in a unit or site | `analyze_alarm_flood` |
| 10 | `POST /alarms/rationalization-candidates` | Recurring, stale and chattering alarms | `get_rationalization_candidates` |
| 11 | `POST /alarms/priority-score` | Priority score and band of one alarm | `score_alarm_priority` |
| 12 | `POST /recommendations/operator-actions` | Recommended actions and probable causes | `get_operator_recommendations` |
| 13 | `POST /calculation-code/generate` | Register a KPI calculation | `generate_kpi_calculation` |
| 14 | `POST /calculation-code/execute` | Run a registered calculation | `execute_kpi_calculation` |
| 15 | `GET /analytics/kpi-definitions` | KPI catalogue | `get_kpi_definitions` |

Request and response schemas are in the simulator's OpenAPI document
(`/docs` on a running simulator) and, from the consumer's side, in
`connectors/alarm_api/request_models.py` and `response_models.py`. The
[tool catalogue](mcp-tool-catalog.md) shows a real request and response for
each operation.

Details worth knowing:

- **Asset search** matches every query word against name, tag and type, and
  orders by `match_score`. An unknown asset returns an empty list, not 404.
- **Alarm filters** `severity`, `status` and `alarm_type` accept comma lists.
- **Summary KPIs** `recurring_rate` and `suppression_candidate_rate` are
  percentages from 0 to 100; `avg_ack_delay` and `avg_duration` are seconds.
- **Correlation** pairs are directional: the target starts after the source,
  within `lag_window_minutes`. `confidence` is the share of source occurrences
  followed by the target, from 0 to 1.
- **Flood windows** are ordered by size, largest first, and their bounds are
  such that `GET /alarms` over the same window returns the same alarms, which
  is what the chaining collection relies on.
- **Calculations.** `calculation_type` selects one of four built-in functions:
  `alarm_flood_index`, `critical_alarm_density`,
  `operator_response_efficiency`, `nuisance_alarm_score`. The `code` field in
  the response is illustrative text. The simulator never executes submitted or
  generated code.

## 3. The simulator's dataset

`alarm_simulator.dataset.build_dataset(seed, reference_time)` generates the
same 3224 alarms for the default seed every time, over 120 days, for 24 assets
at three sites. Random numbers come from seeded generators, one per scenario.
The data contains designed scenarios, so that analyses have something to find:

| Scenario | Where | What the analyses show |
|---|---|---|
| Cavitation chain | Boiler Feed Pump 101 | Low Suction Pressure 22 times in 90 days and rising, followed by High Vibration (9 times, about 6 minutes later) and High Bearing Temperature |
| Alarm flood | Unit 2 | 40 alarms in under 18 minutes after a Boiler 2 trip |
| Stale alarms | Unit 1 | A level transmitter fault and a valve position deviation standing for hours |
| Chattering alarm | Reflux Drum 402, Unit 4 | 66 occurrences of High Level Switch, each under 60 seconds |
| Surge | Two compressors, Unit 3 | Surge Detected followed by High Discharge Temperature |
| Motor alarms | Unit 5, EastRefinery | Winding temperature, vibration, emergency stops; several active alarms |
| Slow acknowledgement | SouthPlant | Operator response efficiency about 76 percent, below the 80 percent review line |

**Fault injection.** With `SIMULATOR_ENABLE_FAULTS=true`, an authenticated
`POST /admin/faults` makes requests under a path prefix return an error, answer
slowly, or time out, optionally for a set number of requests. It exists to
demonstrate and test retry, timeout and partial-failure handling:

```bash
curl -X POST http://127.0.0.1:8000/admin/faults \
  -H "Authorization: Bearer demo-token" -H "Content-Type: application/json" \
  -d '{"path_prefix": "/alarms/correlation", "mode": "error", "status_code": 503}'
curl -X DELETE http://127.0.0.1:8000/admin/faults -H "Authorization: Bearer demo-token"
```

## 4. The connector

`connectors/alarm_api/client.py` is the only code that knows the API's paths,
headers and error shape. The MCP server depends on it; the copilot does not.

| Concern | Implementation |
|---|---|
| Authentication | `Authorization: Bearer <ALARM_API_TOKEN>` on every request; the token is never logged or returned |
| Trace propagation | `trace_id`, `x-client-id`, `x-metadata-tag` from the MCP request metadata; the echoed `trace_id` is returned with the result |
| Typed contracts | A pydantic request model and response model per operation. Requests forbid unknown fields; responses ignore them, so the API can add fields |
| Timeout | `ALARM_API_TIMEOUT_SECONDS` per request (default 10) |
| Retry | Timeouts, connection failures, 429, 502, 503, 504: exponential backoff with jitter, `ALARM_API_MAX_ATTEMPTS` tries (default 3). No operation changes plant data, so a retry is safe; a repeated calculation request leaves at most an unused calculation |
| Pagination | `get_all_alarms` follows `has_next` up to a caller-supplied cap and reports whether the result was truncated |
| Path safety | Identifiers are percent-encoded as one path segment, so an identifier cannot address another resource |
| Contract violations | A body that is not JSON, or does not match the response model, raises `AlarmApiProtocolError` |

**Error mapping**, HTTP to connector exception to MCP error code:

| API answer | Connector exception | MCP error code | Retryable |
|---|---|---|---|
| No answer in time | `AlarmApiTimeoutError` | `UPSTREAM_TIMEOUT` | yes |
| Connection failed | `AlarmApiConnectionError` | `UPSTREAM_UNAVAILABLE` | yes |
| 502, 503, 504 | `AlarmApiUnavailableError` | `UPSTREAM_UNAVAILABLE` | yes |
| 429 | `AlarmApiRateLimitError` | `RATE_LIMITED` | yes |
| 401, 403 | `AlarmApiAuthenticationError` | `UNAUTHENTICATED` | no |
| 404 | `AlarmApiNotFoundError` | `NOT_FOUND` | no |
| 400, 422 | `AlarmApiValidationError` | `INVALID_ARGUMENT` | no |
| Other 5xx | `AlarmApiServerError` | `UPSTREAM_ERROR` | no |
| Unexpected body | `AlarmApiProtocolError` | `UPSTREAM_ERROR` | no |

Error messages shown to a caller come from fixed text or from the API's
documented `error.message`, truncated to 300 characters. A raw response body is
never passed on.

## 5. Multi-step chaining

The ten flows in `postman/chaining/` chain operations by passing a value from
one response into the next request. The copilot performs the same chains
through MCP, with the plan's bindings doing what the Postman scripts do:

| Postman flow | Copilot equivalent |
|---|---|
| CHAIN-01 Asset, Summary, Rationalization | `search_assets` then `get_alarm_summary` and `get_rationalization_candidates` with `{{asset: results[0].asset_id}}` |
| CHAIN-03 Root cause and recommendations | `search_assets`, `analyze_alarm_correlation`, `get_alarms`, `get_asset_metadata`, `get_operator_recommendations` with `{{latest: alarms[0].alarm_id}}` |
| CHAIN-07 Response efficiency and trend | `generate_kpi_calculation` then `execute_kpi_calculation` with `{{generate: calculation_id}}`, and `get_alarm_trends` |
| CHAIN-09 Active, Priority, Recommendation | `get_alarms`, `score_alarm_priority` once per alarm (`for_each`), `get_alarm_details` on the maximum, `get_operator_recommendations` |

## 6. The other source systems

**Maintenance database** (`connectors/maintenance_db`). A SQLite database with
an asset register, work orders and preventive tasks, seeded with a history
that lines up with the alarm data: on Boiler Feed Pump 101 the suction strainer
cleaning is 81 days overdue, a bearing was replaced, and a vibration survey
found a cavitation signature. Assets are keyed by plant tag (`BFP-101`), which
is the field the asset search returns as `tag`. Every statement uses bound
parameters. The only parts of a statement that vary, sort column and
direction, are looked up in fixed tables. `LIKE` wildcards in search text are
escaped.

**Issue tracker** (`connectors/issues`). One interface with two back ends:
GitHub's REST API (`GET /search/issues`, `POST /repos/{owner}/{repo}/issues`)
when `GITHUB_TOKEN` and `GITHUB_REPOSITORY` are set, and a local JSON file
otherwise. Searches are retried on transient failures. Creating an issue is
sent once and never retried, because a retry after a timeout could file a
duplicate. `@name` mentions in issue text are wrapped in backticks, so text
that originated in an alarm or a document cannot notify people.
