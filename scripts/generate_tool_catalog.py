"""Generate docs/mcp-tool-catalog.md from the running MCP servers.

    python scripts/generate_tool_catalog.py

The catalogue is not written by hand. This script builds the three MCP
servers, connects a real MCP client to each, reads every tool's name,
description and schemas through `tools/list`, calls every tool once with the
example arguments below, and records the real response. Run it again after
changing a tool and the document is correct again.

The servers run in this process against the Alarm API simulator, an in-memory
maintenance database and a temporary issue store, so nothing needs starting.
"""

import json
import tempfile
from pathlib import Path
from typing import Any

import anyio
import httpx
from mcp import Client

from alarm_mcp.server import build_server as build_alarm_server
from alarm_simulator.app import create_app as create_simulator
from alarm_simulator.settings import Settings as SimulatorSettings
from connectors.alarm_api.client import AlarmApiClient
from connectors.issues.local import LocalIssueTracker
from connectors.maintenance_db.repository import IN_MEMORY, MaintenanceRepository
from copilot.synthesis.compact import compact
from issues_mcp.server import build_server as build_issues_server
from maintenance_mcp.server import build_server as build_maintenance_server
from opskit.approval import ApprovalSigner
from opskit.mcpkit import McpToolServer
from opskit.timeutil import parse_iso

OUTPUT = Path(__file__).resolve().parent.parent / "docs" / "mcp-tool-catalog.md"
SIGNING_KEY = "catalogue-generation-signing-key"
API_TOKEN = "demo-token"
REFERENCE_TIME = parse_iso("2026-07-01T00:00:00Z")
PERIOD = {"start_time": "2026-04-02T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}
TRACE_META = {"trace_id": "trace-catalogue-example"}
ISSUE = {
    "title": "Recurring high alarms on Boiler Feed Pump 101",
    "body": "## Summary\n\nLow Suction Pressure recurred 22 times in 90 days.",
    "labels": ["alarm-management", "severity:high"],
}
WORK_ORDER = {
    "asset_tag": "BFP-101",
    "title": "Clean suction strainer",
    "description": "Strainer differential pressure is above the 0.5 bar limit.",
    "work_type": "corrective",
    "priority": "high",
}

# Server name -> (how the server authenticates to its source, tool name -> source operation).
SOURCES: dict[str, tuple[str, dict[str, str]]] = {
    "alarm-management": (
        "The server calls the Alarm Management API with `Authorization: Bearer "
        "<ALARM_API_TOKEN>` and the trace headers `trace_id`, `x-client-id` and "
        "`x-metadata-tag`.",
        {
            "get_system_status": "GET /health",
            "search_assets": "GET /assets/search",
            "get_asset_metadata": "GET /assets/{asset_id}/metadata",
            "get_alarms": "GET /alarms (one page, or every page up to `max_items`)",
            "get_alarm_details": "GET /alarms/{alarm_id}",
            "get_alarm_summary": "POST /alarms/summary",
            "get_alarm_trends": "POST /alarms/trends",
            "analyze_alarm_correlation": "POST /alarms/correlation",
            "analyze_alarm_flood": "POST /alarms/flood-analysis",
            "get_rationalization_candidates": "POST /alarms/rationalization-candidates",
            "score_alarm_priority": "POST /alarms/priority-score",
            "get_operator_recommendations": "POST /recommendations/operator-actions",
            "generate_kpi_calculation": "POST /calculation-code/generate",
            "execute_kpi_calculation": "POST /calculation-code/execute",
            "get_kpi_definitions": "GET /analytics/kpi-definitions",
        },
    ),
    "maintenance-workorders": (
        "The server reads and writes its own SQLite database with parameterised statements; "
        "there is no downstream credential.",
        {
            "get_maintenance_history": "SELECT on `work_orders` and `preventive_tasks`",
            "search_work_orders": "SELECT on `work_orders` with allow-listed sort columns",
            "get_work_order": "SELECT one row of `work_orders`",
            "draft_work_order": "SELECT only (asset and open work orders); nothing is written",
            "create_work_order": "INSERT into `work_orders` inside one transaction",
        },
    ),
    "issue-tracker": (
        "With `GITHUB_TOKEN` and `GITHUB_REPOSITORY` set the server calls the GitHub REST API "
        "with `Authorization: Bearer <GITHUB_TOKEN>`; otherwise it uses a local JSON store.",
        {
            "draft_issue": "GET /search/issues (duplicate check); nothing is written",
            "search_issues": "GET /search/issues",
            "create_issue": "POST /repos/{owner}/{repo}/issues (sent once, never retried)",
        },
    ),
}

# Example arguments per tool. A callable receives the outputs gathered so far.
EXAMPLES: dict[str, Any] = {
    "get_system_status": {},
    "search_assets": {"query": "Boiler Feed Pump 101", "limit": 5},
    "get_asset_metadata": {"asset_id": "AST-1001"},
    "get_alarms": {"asset_id": "AST-1001", "severity": ["high", "critical"], "page_size": 2},
    "get_alarm_details": lambda seen: {"alarm_id": seen["get_alarms"]["alarms"][0]["alarm_id"]},
    "get_alarm_summary": {
        "asset_ids": ["AST-1001"],
        "time_range": PERIOD,
        "severity": ["high", "critical"],
        "group_by": ["alarm_name"],
        "kpis": ["alarm_count", "recurring_rate", "avg_ack_delay"],
    },
    "get_alarm_trends": {
        "asset_ids": ["AST-1001"],
        "time_range": PERIOD,
        "bucket": "weekly",
        "metrics": ["alarm_count"],
    },
    "analyze_alarm_correlation": {
        "asset_ids": ["AST-1001"],
        "time_range": PERIOD,
        "lag_window_minutes": 30,
        "severity_threshold": "medium",
        "min_support": 2,
    },
    "analyze_alarm_flood": {"unit": "Unit 2", "time_range": PERIOD},
    "get_rationalization_candidates": {"unit": "Unit 4", "time_range": PERIOD},
    "score_alarm_priority": lambda seen: {"alarm_id": seen["get_alarms"]["alarms"][0]["alarm_id"]},
    "get_operator_recommendations": lambda seen: {
        "alarm_id": seen["get_alarms"]["alarms"][0]["alarm_id"],
        "include_historical_pattern": True,
    },
    "generate_kpi_calculation": {
        "calculation_type": "operator_response_efficiency",
        "filters": {"site": "SouthPlant", **PERIOD},
    },
    "execute_kpi_calculation": lambda seen: {
        "calculation_id": seen["generate_kpi_calculation"]["calculation_id"]
    },
    "get_kpi_definitions": {},
    "get_maintenance_history": {"asset_tag": "BFP-101", "limit": 3},
    "search_work_orders": {"status": ["open", "in_progress"], "limit": 2},
    "get_work_order": {"work_order_id": "WO-2026-0298"},
    "draft_work_order": WORK_ORDER,
    "create_work_order": WORK_ORDER,
    "draft_issue": {
        "title": ISSUE["title"],
        "summary": "Low Suction Pressure recurred 22 times in 90 days and precedes vibration.",
        "asset_name": "Boiler Feed Pump 101",
        "asset_tag": "BFP-101",
        "severity": "high",
        "observations": ["Low Suction Pressure: 22", "High Vibration: 9"],
        "recommended_actions": ["Clean the suction strainer"],
        "references": ["SOP-BFP-001 rev C, section 4.2"],
    },
    "search_issues": {"query": "BFP-101", "state": "open"},
    "create_issue": ISSUE,
}

COMMON_ERRORS = """\
Every tool reports a failure as an MCP result with `isError: true` and this structured body:

```json
{"error": {"code": "NOT_FOUND", "message": "...", "retryable": false,
           "upstream_status": 404, "details": null}}
```

| Code | Meaning | Retryable |
|---|---|---|
| `INVALID_ARGUMENT` | Arguments violate the input schema, or the source rejected them (400, 422). `details` lists each field. | no |
| `NOT_FOUND` | The asset, alarm, calculation, work order or repository does not exist (404). | no |
| `UNAUTHENTICATED` | The source system rejected the server's own credentials (401, 403). | no |
| `UPSTREAM_TIMEOUT` | The source system did not answer within the timeout. | yes |
| `UPSTREAM_UNAVAILABLE` | The source system could not be reached or answered 502, 503 or 504. | yes |
| `RATE_LIMITED` | The source system answered 429. | yes |
| `UPSTREAM_ERROR` | Another source failure, or a response that breaks the contract. | no |
| `APPROVAL_REQUIRED` | A write tool was called without an approval token. | no |
| `APPROVAL_INVALID` | The approval token is forged, expired, already used, or was issued for other arguments. | no |
| `INTERNAL` | A defect in the server. The message is generic; the detail is in the server log. | no |

An unknown tool name is a protocol error (JSON-RPC `-32602`), as the MCP specification requires.
A request without a valid bearer token is rejected with HTTP 401 and JSON-RPC error `-32001`
before it reaches any tool.

Every result, success or failure, carries execution metadata in `_meta`:
`trace_id`, `server`, `tool`, `outcome`, `duration_ms`, `attempts` (calls made to the source
system) and `upstream_status`. The alarm server adds `upstream_trace_id`, the trace identifier
echoed by the Alarm API.
"""

TIMEOUTS = {
    "alarm-management": (
        "Each HTTP request to the Alarm API is limited by `ALARM_API_TIMEOUT_SECONDS` "
        "(default 10). Timeouts, connection failures and 429, 502, 503, 504 responses are "
        "retried with exponential backoff and jitter up to `ALARM_API_MAX_ATTEMPTS` tries "
        "(default 3). Every operation is read-only, so a retry is safe."
    ),
    "maintenance-workorders": (
        "Database calls are local and run in a worker thread; there is no network timeout. "
        "The copilot bounds the whole call with `MCP_CALL_TIMEOUT_SECONDS` (default 45)."
    ),
    "issue-tracker": (
        "Each GitHub request is limited to 15 seconds. Searches are retried on transient "
        "failures; `create_issue` is sent exactly once, because a retry could file a duplicate."
    ),
}


def build_servers(simulator: Any, issue_store: Path) -> list[McpToolServer]:
    """Build the three servers over in-memory back ends."""
    alarm_client = AlarmApiClient(
        base_url="http://alarm-api:8000",
        token=API_TOKEN,
        client_id="alarm-management-mcp",
        http_client=httpx.AsyncClient(transport=httpx.ASGITransport(app=simulator)),
    )
    return [
        build_alarm_server(alarm_client),
        build_maintenance_server(MaintenanceRepository(IN_MEMORY, REFERENCE_TIME), SIGNING_KEY),
        build_issues_server(LocalIssueTracker(issue_store), SIGNING_KEY),
    ]


def _kind(tool: Any, *, requires_approval: bool) -> str:
    """Describe in one phrase what a tool is allowed to do."""
    if requires_approval:
        return "write, requires a signed human approval"
    annotations = tool.annotations
    if annotations is not None and annotations.read_only_hint:
        return "read-only"
    return (
        "stores a request record in the source system and changes no plant data; needs no "
        "approval; not idempotent, so the copilot does not retry it"
    )


def fenced_json(value: Any) -> str:
    """Render a value as a fenced JSON block."""
    return "```json\n" + json.dumps(value, indent=2) + "\n```"


def collapsed(summary: str, body: str) -> str:
    """Wrap a block in a collapsible section so the page stays readable."""
    return f"<details>\n<summary>{summary}</summary>\n\n{body}\n\n</details>"


async def document_server(server: McpToolServer, seen: dict[str, Any]) -> list[str]:
    """Return the Markdown for one server and all of its tools."""
    authentication, operations = SOURCES[server.name]
    signer = ApprovalSigner(SIGNING_KEY)
    lines = [f"## Server `{server.name}`", ""]
    async with Client(server.server) as client:
        tools = (await client.list_tools()).tools
        lines += [
            f"{client.instructions}",
            "",
            f"- **Tools:** {len(tools)}",
            f"- **Start independently:** `python -m {MODULES[server.name]}` (streamable HTTP) "
            f"or `python -m {MODULES[server.name]} --transport stdio`",
            "- **Client authentication:** `Authorization: Bearer <token>` on `/mcp`; "
            "`/health` is open.",
            f"- **Source authentication:** {authentication}",
            f"- **Timeout and retry:** {TIMEOUTS[server.name]}",
            "",
        ]
        for tool in tools:
            example = EXAMPLES[tool.name]
            arguments = example(seen) if callable(example) else example
            requires_approval = bool((tool.meta or {}).get("requires_approval"))
            call_arguments = dict(arguments)
            if requires_approval:
                token = signer.issue(f"{server.name}.{tool.name}", arguments)
                call_arguments["approval"] = token
            result = await client.call_tool(tool.name, call_arguments, meta=TRACE_META)  # type: ignore[arg-type]
            if result.is_error:
                raise RuntimeError(f"{tool.name} failed: {result.structured_content}")
            seen[tool.name] = result.structured_content
            shown_arguments = (
                {**arguments, "approval": "<signed token issued after human approval>"}
                if requires_approval
                else arguments
            )
            kind = _kind(tool, requires_approval=requires_approval)
            lines += [
                f"### `{tool.name}`",
                "",
                f"**Purpose.** {tool.description}",
                "",
                f"- **Kind:** {kind}",
                f"- **Source operation:** {operations[tool.name]}",
                "- **Errors:** see [Error behaviour](#error-behaviour)"
                + (
                    "; additionally `APPROVAL_REQUIRED` and `APPROVAL_INVALID`"
                    if requires_approval
                    else ""
                ),
                "",
                collapsed("Input schema", fenced_json(tool.input_schema)),
                "",
                collapsed("Output schema", fenced_json(tool.output_schema)),
                "",
                "**Example invocation**",
                "",
                fenced_json({"name": tool.name, "arguments": shown_arguments}),
                "",
                "**Example response** (`structuredContent`, long lists and strings shortened)",
                "",
                fenced_json(compact(result.structured_content, max_items=2, max_text=220)),
                "",
            ]
    return lines


MODULES = {
    "alarm-management": "alarm_mcp",
    "maintenance-workorders": "maintenance_mcp",
    "issue-tracker": "issues_mcp",
}


async def generate() -> str:
    """Return the whole catalogue as Markdown."""
    simulator = create_simulator(SimulatorSettings(api_token=API_TOKEN))
    seen: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as directory:
        servers = build_servers(simulator, Path(directory) / "issues.json")
        sections: list[str] = []
        for server in servers:
            sections += await document_server(server, seen)
    total = sum(len(SOURCES[name][1]) for name in SOURCES)
    header = [
        "# MCP Tool Catalogue",
        "",
        "> Generated by `scripts/generate_tool_catalog.py` from the live servers. "
        "Do not edit by hand; run the script again after changing a tool.",
        "",
        f"The copilot uses {len(SOURCES)} MCP servers that together expose {total} tools. "
        "All three are built on the same toolkit (`libs/opskit/mcpkit`), so input validation, "
        "output validation, error mapping, trace propagation and approval checks behave "
        "identically on every tool.",
        "",
        "| Server | Tools | Source system | Writes |",
        "|---|---|---|---|",
        "| `alarm-management` | 15 | Alarm Management API (HTTP) | none |",
        "| `maintenance-workorders` | 5 | Maintenance database (SQLite) | `create_work_order` |",
        "| `issue-tracker` | 3 | GitHub Issues or a local store | `create_issue` |",
        "",
        "## Error behaviour",
        "",
        COMMON_ERRORS,
        "## Trace metadata",
        "",
        "A caller passes `trace_id`, and optionally `request_id`, `conversation_id`, "
        "`client_id` and `metadata_tag`, in the MCP request `_meta`. The server binds them to "
        "its log lines and, for the alarm server, forwards them as the `trace_id`, "
        "`x-client-id` and `x-metadata-tag` headers of the Alarm API request. When no "
        "`trace_id` is sent the server generates one.",
        "",
    ]
    return "\n".join([*header, *sections]).rstrip() + "\n"


def main() -> None:
    """Write the catalogue."""
    OUTPUT.write_text(anyio.run(generate), encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
