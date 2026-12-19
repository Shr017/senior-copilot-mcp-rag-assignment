"""Tests for the alarm-management MCP server.

The server is driven through a real MCP client, and its tools call the real
Alarm API simulator over an in-memory HTTP transport. Nothing is mocked: a
passing test means the tool executed against the source system and returned
output that satisfies its published schema.
"""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from mcp import Client

from alarm_mcp.error_mapping import to_tool_error
from alarm_mcp.server import build_api_client, build_server
from alarm_mcp.settings import AlarmMcpSettings
from alarm_simulator.app import create_app
from alarm_simulator.settings import Settings
from connectors.alarm_api.client import AlarmApiClient
from connectors.alarm_api.errors import (
    AlarmApiAuthenticationError,
    AlarmApiConnectionError,
    AlarmApiNotFoundError,
    AlarmApiProtocolError,
    AlarmApiRateLimitError,
    AlarmApiServerError,
    AlarmApiTimeoutError,
    AlarmApiUnavailableError,
    AlarmApiValidationError,
)
from opskit.errors import ErrorCode
from opskit.retry import RetryPolicy

TOKEN = "demo-token"
BASE_URL = "http://alarm-api.test"
PERIOD = {"start_time": "2026-04-02T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}
PUMP = "AST-1001"

EXPECTED_TOOLS = [
    "get_system_status",
    "search_assets",
    "get_asset_metadata",
    "get_alarms",
    "get_alarm_details",
    "get_alarm_summary",
    "get_alarm_trends",
    "analyze_alarm_correlation",
    "analyze_alarm_flood",
    "get_rationalization_candidates",
    "score_alarm_priority",
    "get_operator_recommendations",
    "generate_kpi_calculation",
    "execute_kpi_calculation",
    "get_kpi_definitions",
]


@pytest.fixture(scope="module")
def simulator() -> Any:
    return create_app(Settings(api_token=TOKEN, enable_faults=True))


def api_client(simulator: Any, *, token: str = TOKEN, max_attempts: int = 3) -> AlarmApiClient:
    async def no_sleep(_seconds: float) -> None:
        return None

    return AlarmApiClient(
        base_url=BASE_URL,
        token=token,
        client_id="alarm-management-mcp",
        retry_policy=RetryPolicy(max_attempts=max_attempts, base_delay_seconds=0.0),
        http_client=httpx.AsyncClient(transport=httpx.ASGITransport(app=simulator)),
        sleep=no_sleep,
    )


@pytest.fixture
async def client(simulator: Any) -> AsyncIterator[Client]:
    async with Client(build_server(api_client(simulator)).server) as connected:
        yield connected


@pytest.fixture
async def admin(simulator: Any) -> AsyncIterator[httpx.AsyncClient]:
    """Direct access to the simulator's fault-injection route, for test set-up only."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=simulator),
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as http:
        yield http
        await http.delete("/admin/faults")


async def call(client: Client, tool: str, arguments: dict[str, Any]) -> Any:
    result = await client.call_tool(tool, arguments, meta={"trace_id": "trace-alarm-mcp"})
    assert not result.is_error, result.structured_content
    return result.structured_content


def error_of(result: Any) -> dict[str, Any]:
    assert result.is_error
    body: dict[str, Any] = result.structured_content["error"]
    return body


# --- discovery --------------------------------------------------------------


@pytest.mark.anyio
async def test_server_registers_fifteen_tools_with_schemas_and_no_write_to_plant_data(
    client: Client,
) -> None:
    tools = (await client.list_tools()).tools

    assert [tool.name for tool in tools] == EXPECTED_TOOLS
    for tool in tools:
        assert tool.description
        assert len(tool.description) > 40
        assert tool.input_schema["type"] == "object"
        assert tool.output_schema is not None
        assert tool.annotations is not None
        assert tool.annotations.destructive_hint is False
        assert tool.meta == {"requires_approval": False}
    not_read_only = [tool.name for tool in tools if not tool.annotations.read_only_hint]  # type: ignore[union-attr]
    not_idempotent = [tool.name for tool in tools if not tool.annotations.idempotent_hint]  # type: ignore[union-attr]
    assert not_read_only == ["generate_kpi_calculation"]
    assert not_idempotent == ["generate_kpi_calculation"]


@pytest.mark.anyio
async def test_input_schemas_publish_the_allowed_values(client: Client) -> None:
    tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    summary = tools["get_alarm_summary"].input_schema
    assert summary["required"] == ["time_range"]
    assert summary["additionalProperties"] is False
    assert summary["$defs"]["Severity"]["enum"] == ["low", "medium", "high", "critical"]
    assert "recurring_rate" in summary["$defs"]["SummaryKpi"]["enum"]
    assert tools["get_alarms"].input_schema["properties"]["page_size"]["maximum"] == 500


# --- every tool executes against the source system --------------------------


@pytest.mark.anyio
async def test_system_status_reports_the_reference_time(client: Client) -> None:
    status = await call(client, "get_system_status", {})

    assert status["status"] == "ok"
    assert status["reference_time"] == "2026-07-01T00:00:00Z"
    assert status["counts"]["assets"] == 24


@pytest.mark.anyio
async def test_asset_is_resolved_by_name(client: Client) -> None:
    found = await call(client, "search_assets", {"query": "Boiler Feed Pump 101", "limit": 5})

    first = found["results"][0]
    assert (first["asset_id"], first["tag"], first["asset_type"]) == (PUMP, "BFP-101", "pump")
    assert first["site"] == "NorthPlant"


@pytest.mark.anyio
async def test_asset_metadata_includes_setpoints_and_related_equipment(client: Client) -> None:
    metadata = await call(client, "get_asset_metadata", {"asset_id": PUMP})

    setpoints = {item["alarm_name"]: item for item in metadata["alarm_setpoints"]}
    assert setpoints["Low Suction Pressure"]["setpoint"] == 3.0
    assert any(item["relationship"] == "standby" for item in metadata["related_assets"])


@pytest.mark.anyio
async def test_alarm_chain_from_list_to_details_priority_and_recommendations(
    client: Client,
) -> None:
    page = await call(
        client,
        "get_alarms",
        {"asset_id": PUMP, "severity": ["high", "critical"], "page_size": 1},
    )
    alarm_id = page["alarms"][0]["alarm_id"]

    details = await call(client, "get_alarm_details", {"alarm_id": alarm_id})
    priority = await call(client, "score_alarm_priority", {"alarm_id": alarm_id})
    advice = await call(
        client,
        "get_operator_recommendations",
        {"alarm_id": alarm_id, "include_asset_context": True, "include_historical_pattern": True},
    )

    assert page["returned"] == 1
    assert page["has_more"] is True
    assert details["alarm_id"] == alarm_id
    assert details["alarm_name"] == "Low Suction Pressure"
    assert priority["priority_band"] == "P1"
    assert 0 <= priority["priority_score"] <= 100
    assert advice["asset_context"]["asset_type"] == "pump"
    assert advice["historical_pattern"]["occurrences_last_90_days"] == 22
    assert any("strainer" in step["action"].lower() for step in advice["recommendations"])


@pytest.mark.anyio
async def test_summary_finds_the_recurring_alarms_of_the_pump(client: Client) -> None:
    summary = await call(
        client,
        "get_alarm_summary",
        {
            "asset_ids": [PUMP],
            "time_range": PERIOD,
            "severity": ["high", "critical"],
            "group_by": ["alarm_name"],
            "kpis": ["alarm_count", "recurring_rate"],
        },
    )

    counts = {
        group["key"]["alarm_name"]: group["kpis"]["alarm_count"] for group in summary["groups"]
    }
    assert counts == {
        "Low Suction Pressure": 22,
        "High Bearing Temperature": 11,
        "High Vibration": 9,
        "Seal Leak Detected": 2,
    }
    assert summary["totals"]["alarm_count"] == 44


@pytest.mark.anyio
async def test_a_period_without_an_offset_is_read_as_utc(client: Client) -> None:
    naive = {"start_time": "2026-04-02T00:00:00", "end_time": "2026-07-01T00:00:00"}
    arguments = {"asset_id": PUMP, "severity": ["high", "critical"], "page_size": 5}

    with_offset = await client.call_tool("get_alarms", {**arguments, **PERIOD})
    without_offset = await client.call_tool("get_alarms", {**arguments, **naive})

    assert not without_offset.is_error
    assert without_offset.structured_content == with_offset.structured_content
    assert without_offset.structured_content["total_items"] > 0


@pytest.mark.anyio
async def test_trends_correlation_flood_and_rationalization(client: Client) -> None:
    trends = await call(
        client,
        "get_alarm_trends",
        {"asset_ids": [PUMP], "time_range": PERIOD, "bucket": "weekly", "metrics": ["alarm_count"]},
    )
    correlation = await call(
        client,
        "analyze_alarm_correlation",
        {"asset_ids": [PUMP], "time_range": PERIOD, "severity_threshold": "medium"},
    )
    flood = await call(client, "analyze_alarm_flood", {"unit": "Unit 2", "time_range": PERIOD})
    candidates = await call(
        client, "get_rationalization_candidates", {"unit": "Unit 4", "time_range": PERIOD}
    )

    assert trends["trend"]["alarm_count"]["direction"] == "increasing"
    top = correlation["pairs"][0]
    assert (top["source"]["alarm_name"], top["target"]["alarm_name"]) == (
        "Low Suction Pressure",
        "High Vibration",
    )
    assert top["support"] == 9
    assert flood["flood_windows"][0]["alarm_count"] == 40
    chattering = candidates["candidates"][0]
    assert chattering["alarm_name"] == "High Level Switch"
    assert "chattering" in chattering["reasons"]


@pytest.mark.anyio
async def test_kpi_calculation_is_generated_then_executed(client: Client) -> None:
    generated = await call(
        client,
        "generate_kpi_calculation",
        {
            "calculation_type": "operator_response_efficiency",
            "filters": {"site": "SouthPlant", **PERIOD},
        },
    )
    executed = await call(
        client, "execute_kpi_calculation", {"calculation_id": generated["calculation_id"]}
    )
    definitions = await call(client, "get_kpi_definitions", {})

    assert generated["calculation_id"].startswith("calc-")
    assert executed["calculation_type"] == "operator_response_efficiency"
    assert executed["result"]["unit"] == "percent"
    assert executed["result"]["target"] == 90.0
    assert executed["result"]["meets_target"] is False
    assert "operator_response_efficiency" in {kpi["name"] for kpi in definitions["kpis"]}


# --- pagination -------------------------------------------------------------


@pytest.mark.anyio
async def test_all_pages_are_fetched_up_to_the_cap(client: Client) -> None:
    result = await call(
        client,
        "get_alarms",
        {"site": "NorthPlant", "page_size": 100, "fetch_all_pages": True, "max_items": 250},
    )

    identifiers = [alarm["alarm_id"] for alarm in result["alarms"]]
    assert result["returned"] == 250
    assert len(set(identifiers)) == 250
    assert result["pages_fetched"] == 3
    assert result["total_items"] > 250
    assert result["has_more"] is True


@pytest.mark.anyio
async def test_all_pages_of_a_small_result_are_complete(client: Client) -> None:
    result = await call(
        client,
        "get_alarms",
        {"asset_id": "AST-1002", "page_size": 2, "fetch_all_pages": True, "max_items": 50},
    )

    assert result["returned"] == result["total_items"] == 6
    assert result["pages_fetched"] == 3
    assert result["has_more"] is False


# --- trace, authentication and failures -------------------------------------


@pytest.mark.anyio
async def test_trace_identifier_reaches_the_alarm_api_and_comes_back(client: Client) -> None:
    result = await client.call_tool(
        "search_assets",
        {"query": "compressor"},
        meta={"trace_id": "trace-end-to-end", "client_id": "copilot", "metadata_tag": "unit"},
    )

    assert result.meta is not None
    assert result.meta["trace_id"] == "trace-end-to-end"
    assert result.meta["upstream_trace_id"] == "trace-end-to-end"
    assert result.meta["upstream_status"] == 200
    assert result.meta["attempts"] == 1


@pytest.mark.anyio
async def test_invalid_arguments_never_reach_the_alarm_api(client: Client) -> None:
    result = await client.call_tool(
        "get_alarm_summary",
        {"time_range": {"start_time": PERIOD["end_time"], "end_time": PERIOD["start_time"]}},
    )

    error = error_of(result)
    assert error["code"] == "INVALID_ARGUMENT"
    assert "start_time must be earlier than end_time" in error["details"][0]["message"]
    assert result.meta is not None
    assert result.meta.get("upstream_status") is None


@pytest.mark.anyio
async def test_unknown_alarm_maps_to_not_found(client: Client) -> None:
    result = await client.call_tool("get_alarm_details", {"alarm_id": "ALM-999999"})

    error = error_of(result)
    assert error["code"] == "NOT_FOUND"
    assert error["upstream_status"] == 404
    assert error["retryable"] is False


@pytest.mark.anyio
async def test_rejected_api_token_maps_to_unauthenticated_without_leaking_it(
    simulator: Any,
) -> None:
    server = build_server(api_client(simulator, token="wrong-token-value"))
    async with Client(server.server) as client:
        result = await client.call_tool("search_assets", {"query": "pump"})

    error = error_of(result)
    assert error["code"] == "UNAUTHENTICATED"
    assert error["upstream_status"] == 401
    assert "wrong-token-value" not in str(result.structured_content)


@pytest.mark.anyio
async def test_transient_api_failure_is_retried_and_reported(
    client: Client, admin: httpx.AsyncClient
) -> None:
    await admin.post(
        "/admin/faults",
        json={"path_prefix": "/assets/search", "mode": "error", "status_code": 503, "remaining": 2},
    )

    result = await client.call_tool("search_assets", {"query": "pump"})

    assert not result.is_error
    assert result.meta is not None
    assert result.meta["attempts"] == 3
    assert result.meta["upstream_status"] == 200


@pytest.mark.anyio
async def test_persistent_api_failure_maps_to_upstream_unavailable(
    client: Client, admin: httpx.AsyncClient
) -> None:
    await admin.post(
        "/admin/faults", json={"path_prefix": "/alarms", "mode": "error", "status_code": 503}
    )

    result = await client.call_tool("get_alarms", {"asset_id": PUMP})

    error = error_of(result)
    assert error["code"] == "UPSTREAM_UNAVAILABLE"
    assert error["retryable"] is True
    assert error["upstream_status"] == 503
    assert result.meta is not None
    assert result.meta["attempts"] == 3


@pytest.mark.anyio
async def test_rate_limited_api_maps_to_rate_limited(
    client: Client, admin: httpx.AsyncClient
) -> None:
    await admin.post(
        "/admin/faults",
        json={"path_prefix": "/analytics", "mode": "error", "status_code": 429},
    )

    result = await client.call_tool("get_kpi_definitions", {})

    assert error_of(result)["code"] == "RATE_LIMITED"


# --- error mapping table and configuration ----------------------------------


@pytest.mark.parametrize(
    ("error", "code", "retryable"),
    [
        (AlarmApiTimeoutError("slow"), ErrorCode.UPSTREAM_TIMEOUT, True),
        (AlarmApiConnectionError("down"), ErrorCode.UPSTREAM_UNAVAILABLE, True),
        (AlarmApiUnavailableError("503", status_code=503), ErrorCode.UPSTREAM_UNAVAILABLE, True),
        (AlarmApiRateLimitError("429", status_code=429), ErrorCode.RATE_LIMITED, True),
        (AlarmApiAuthenticationError("401", status_code=401), ErrorCode.UNAUTHENTICATED, False),
        (AlarmApiNotFoundError("404", status_code=404), ErrorCode.NOT_FOUND, False),
        (AlarmApiValidationError("422", status_code=422), ErrorCode.INVALID_ARGUMENT, False),
        (AlarmApiServerError("500", status_code=500), ErrorCode.UPSTREAM_ERROR, False),
        (AlarmApiProtocolError("bad body", status_code=200), ErrorCode.UPSTREAM_ERROR, False),
    ],
)
def test_every_api_failure_has_a_tool_error(
    error: Exception, code: ErrorCode, retryable: bool
) -> None:
    error.attempts = 2  # type: ignore[attr-defined]

    mapped = to_tool_error(error)  # type: ignore[arg-type]

    assert mapped.code is code
    assert mapped.retryable is retryable
    assert mapped.attempts == 2
    assert mapped.upstream_status == getattr(error, "status_code", None)


@pytest.mark.anyio
async def test_settings_configure_the_api_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALARM_API_BASE_URL", "http://alarm-api:8000/")
    monkeypatch.setenv("ALARM_API_TOKEN", "configured-token")
    monkeypatch.setenv("ALARM_API_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("ALARM_MCP_PORT", "9100")
    monkeypatch.setenv("ALARM_MCP_AUTH_TOKEN", "mcp-token")

    settings = AlarmMcpSettings()
    api = build_api_client(settings)

    assert settings.port == 9100
    assert settings.auth_token.get_secret_value() == "mcp-token"
    assert settings.alarm_api_max_attempts == 5
    assert "configured-token" not in repr(settings)
    assert api._base_url == "http://alarm-api:8000"
    await api.aclose()
