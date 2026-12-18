"""Build the real MCP servers inside the test process.

Orchestration tests exercise the same server code that runs in production.
Only the outermost edges are replaced: the Alarm API is reached through an
in-memory transport, the maintenance database lives in memory, and issues go
to a temporary local store.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from mcp.server import Server

from alarm_mcp.server import build_server as build_alarm_server
from connectors.alarm_api.client import AlarmApiClient
from connectors.issues.local import LocalIssueTracker
from connectors.maintenance_db.repository import IN_MEMORY, MaintenanceRepository
from issues_mcp.server import build_server as build_issues_server
from maintenance_mcp.server import build_server as build_maintenance_server
from opskit.retry import RetryPolicy

REFERENCE_TIME = datetime(2026, 7, 1, tzinfo=UTC)
SIGNING_KEY = "integration-test-signing-key-01"
ALARM_API_TOKEN = "demo-token"
ALARM_SERVER = "alarm-management"
MAINTENANCE_SERVER = "maintenance-workorders"
ISSUES_SERVER = "issue-tracker"


def unreachable_alarm_api() -> httpx.AsyncClient:
    """Return an HTTP client for which the Alarm API is always down."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    return httpx.AsyncClient(transport=httpx.MockTransport(refuse))


def alarm_api_over(app: Any) -> httpx.AsyncClient:
    """Return an HTTP client that calls an ASGI application directly."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app))


def build_servers(
    issue_store: Path,
    *,
    alarm_http_client: httpx.AsyncClient | None = None,
    maintenance_repository: MaintenanceRepository | None = None,
) -> dict[str, Server[Any]]:
    """Build the three MCP servers and return them by name."""
    alarm_client = AlarmApiClient(
        base_url="http://alarm-api.test",
        token=ALARM_API_TOKEN,
        client_id="alarm-management-mcp",
        retry_policy=RetryPolicy(max_attempts=2, base_delay_seconds=0.0),
        http_client=alarm_http_client if alarm_http_client is not None else unreachable_alarm_api(),
    )
    repository = (
        maintenance_repository
        if maintenance_repository is not None
        else MaintenanceRepository(IN_MEMORY, REFERENCE_TIME)
    )
    return {
        ALARM_SERVER: build_alarm_server(alarm_client).server,
        MAINTENANCE_SERVER: build_maintenance_server(repository, SIGNING_KEY).server,
        ISSUES_SERVER: build_issues_server(LocalIssueTracker(issue_store), SIGNING_KEY).server,
    }
