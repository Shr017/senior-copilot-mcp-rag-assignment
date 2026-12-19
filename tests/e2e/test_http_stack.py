"""End-to-end test over real HTTP: every service on its own local port.

The in-process tests prove the logic. This test proves the wiring the
composed system depends on: the backend reaches three MCP servers over
streamable HTTP with bearer tokens, the alarm server reaches the Alarm API
over HTTP with its own token, and one trace identifier travels the whole way.
"""

from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alarm_mcp.server import build_server as build_alarm_server
from connectors.alarm_api.client import AlarmApiClient
from connectors.issues.local import LocalIssueTracker
from connectors.maintenance_db.repository import IN_MEMORY, MaintenanceRepository
from copilot.api.app import create_app
from copilot.api.services import Services, build_services
from copilot.registry.config import McpServerConfig
from copilot.retrieval.port import DocumentRetriever
from copilot.settings import CopilotSettings
from issues_mcp.server import build_server as build_issues_server
from maintenance_mcp.server import build_server as build_maintenance_server
from opskit.mcpkit.http import create_http_app
from support.app import backend_settings, build_simulator
from support.runs import chat
from support.servers import LOCALHOST, serve_in_thread
from support.stack import ALARM_API_TOKEN, REFERENCE_TIME, SIGNING_KEY

pytestmark = pytest.mark.e2e

REQUEST = (
    "Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the last 90 days, "
    "identify likely contributing factors, retrieve the relevant operating procedure, and "
    "provide recommended actions with source evidence."
)
TOKENS = {
    "alarm-management": "alarm-mcp-token-0001",
    "maintenance-workorders": "maintenance-mcp-token-0002",
    "issue-tracker": "issues-mcp-token-0003",
}


@dataclass(frozen=True, slots=True)
class HttpStack:
    """Where each service of the stack listens."""

    simulator_url: str
    servers: list[McpServerConfig]


@pytest.fixture(scope="module")
def http_stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[HttpStack]:
    issue_store = tmp_path_factory.mktemp("issues") / "issues.json"
    with ExitStack() as stack:
        simulator_url = stack.enter_context(serve_in_thread(build_simulator()))
        tool_servers = {
            "alarm-management": build_alarm_server(
                AlarmApiClient(
                    base_url=simulator_url, token=ALARM_API_TOKEN, client_id="alarm-management-mcp"
                )
            ),
            "maintenance-workorders": build_maintenance_server(
                MaintenanceRepository(IN_MEMORY, REFERENCE_TIME), SIGNING_KEY
            ),
            "issue-tracker": build_issues_server(LocalIssueTracker(issue_store), SIGNING_KEY),
        }
        servers = []
        for name, tool_server in tool_servers.items():
            app = create_http_app(tool_server, auth_token=TOKENS[name], host=LOCALHOST)
            url = stack.enter_context(serve_in_thread(app))
            servers.append(McpServerConfig(name=name, url=f"{url}/mcp", token=TOKENS[name]))
        yield HttpStack(simulator_url=simulator_url, servers=servers)


def backend_over_http(
    servers: list[McpServerConfig], retriever: DocumentRetriever, **settings: float
) -> TestClient:
    async def assemble(configured: CopilotSettings) -> Services:
        return build_services(configured, servers=servers, retriever=retriever, llm=None)

    return TestClient(create_app(backend_settings(**settings), assemble))


def test_acceptance_scenario_over_real_http_with_authentication_and_tracing(
    http_stack: HttpStack, corpus_retriever: DocumentRetriever
) -> None:
    with backend_over_http(http_stack.servers, corpus_retriever) as client:
        run = chat(client, REQUEST)
        discovered = client.get("/api/mcp/servers").json()["servers"]

    assert [server["status"] for server in discovered] == ["available"] * 3
    assert all(server["url"].startswith(f"http://{LOCALHOST}:") for server in discovered)
    assert run.status == "completed"
    assert len(run.steps) == 9
    assert all(step["status"] == "completed" for step in run.steps.values())
    alarm_steps = [step for step in run.steps.values() if step["server"] == "alarm-management"]
    assert len(alarm_steps) == 7
    for step in alarm_steps:
        assert step["trace_id"] == run.trace_id
        assert step["upstream_trace_id"] == run.trace_id
        assert step["upstream_status"] == 200
    assert run.steps["maintenance"]["output"]["asset"]["asset_tag"] == "BFP-101"
    assert run.evidence["retrieval_confidence"] == "high"
    assert run.cited() <= run.evidence_ids()
    assert any(citation.startswith("D") for citation in run.cited())
    assert run.answer["confidence"] == "high"


def test_a_server_that_rejects_the_token_is_reported_as_unavailable(
    http_stack: HttpStack, corpus_retriever: DocumentRetriever
) -> None:
    servers = [
        McpServerConfig(name=server.name, url=server.url, token="wrong-token")
        if server.name == "maintenance-workorders"
        else server
        for server in http_stack.servers
    ]

    with backend_over_http(servers, corpus_retriever) as client:
        discovered = {
            item["name"]: item for item in client.get("/api/mcp/servers").json()["servers"]
        }
        run = chat(client, "Investigate recurring high-severity alarms for BFP-101")

    rejected = discovered["maintenance-workorders"]
    assert rejected["status"] == "unavailable"
    assert rejected["error"] == "The MCP server rejected the copilot's credentials."
    assert "wrong-token" not in str(discovered)
    assert discovered["alarm-management"]["status"] == "available"
    assert run.steps["maintenance"]["error"]["code"] == "TOOL_UNAVAILABLE"
    assert run.status == "partial"


def test_a_server_that_is_down_is_reported_and_the_others_still_work(
    http_stack: HttpStack, corpus_retriever: DocumentRetriever, tmp_path: Path
) -> None:
    servers = [
        McpServerConfig(name=server.name, url=f"http://{LOCALHOST}:9/mcp", token=server.token)
        if server.name == "issue-tracker"
        else server
        for server in http_stack.servers
    ]

    with backend_over_http(servers, corpus_retriever, mcp_discovery_timeout_seconds=5.0) as client:
        discovered = {
            item["name"]: item for item in client.get("/api/mcp/servers").json()["servers"]
        }
        run = chat(client, "Find recurring alarms for BFP-101 and prepare a GitHub issue draft.")

    assert discovered["issue-tracker"]["status"] == "unavailable"
    assert discovered["issue-tracker"]["tools"] == []
    assert run.steps["issue"]["status"] == "failed"
    assert run.steps["issue"]["error"]["code"] == "TOOL_UNAVAILABLE"
    assert run.steps["summary"]["status"] == "completed"
    assert run.answer["drafts"] == []
    assert any("issue-tracker.draft_issue failed" in gap for gap in run.answer["gaps"])


def test_the_alarm_api_rejects_a_request_without_its_token(http_stack: HttpStack) -> None:
    import httpx

    unauthenticated = httpx.get(
        f"{http_stack.simulator_url}/assets/search", params={"query": "pump"}
    )
    mcp_without_token = httpx.post(http_stack.servers[0].url, json={})

    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHORIZED"
    assert mcp_without_token.status_code == 401
