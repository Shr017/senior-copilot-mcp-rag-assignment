"""Tests for the maintenance-workorders MCP server through a real MCP client."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from mcp import Client

from connectors.maintenance_db.models import NewWorkOrder
from connectors.maintenance_db.repository import IN_MEMORY, MaintenanceRepository
from maintenance_mcp.server import build_repository, build_server
from maintenance_mcp.settings import MaintenanceMcpSettings
from opskit.approval import ApprovalSigner

SIGNING_KEY = "maintenance-test-signing-key-01"
REFERENCE = datetime(2026, 7, 1, tzinfo=UTC)
WORK_ORDER = {
    "asset_tag": "BFP-101",
    "title": "Clean suction strainer",
    "description": "Strainer differential pressure above the 0.5 bar limit.",
    "work_type": "corrective",
    "priority": "high",
}


@pytest.fixture
def repository() -> Iterator[MaintenanceRepository]:
    repo = MaintenanceRepository(IN_MEMORY, REFERENCE)
    yield repo
    repo.close()


@pytest.fixture
async def client(repository: MaintenanceRepository) -> AsyncIterator[Client]:
    async with Client(build_server(repository, SIGNING_KEY).server) as connected:
        yield connected


def error_of(result: Any) -> dict[str, Any]:
    assert result.is_error
    body: dict[str, Any] = result.structured_content["error"]
    return body


@pytest.mark.anyio
async def test_server_registers_five_tools_and_one_write(client: Client) -> None:
    tools = (await client.list_tools()).tools

    assert [tool.name for tool in tools] == [
        "get_maintenance_history",
        "search_work_orders",
        "get_work_order",
        "draft_work_order",
        "create_work_order",
    ]
    writes = [tool.name for tool in tools if tool.meta == {"requires_approval": True}]
    assert writes == ["create_work_order"]
    assert all(tool.output_schema is not None for tool in tools)


@pytest.mark.anyio
async def test_history_combines_work_orders_tasks_and_summary(client: Client) -> None:
    result = await client.call_tool("get_maintenance_history", {"asset_tag": "BFP-101"})

    history = result.structured_content
    assert history["asset"]["asset_name"] == "Boiler Feed Pump 101"
    assert [order["work_order_id"] for order in history["work_orders"]] == [
        "WO-2026-0317",
        "WO-2026-0298",
        "WO-2026-0231",
        "WO-2026-0190",
        "WO-2026-0112",
    ]
    assert history["preventive_tasks"][0]["task_name"] == "Suction strainer cleaning"
    assert history["preventive_tasks"][0]["state"] == "overdue"
    assert history["preventive_tasks"][0]["days_overdue"] == 81
    assert history["summary"] == {
        "total_work_orders": 5,
        "returned_work_orders": 5,
        "open_work_orders": 1,
        "completed_work_orders": 4,
        "corrective_work_orders": 2,
        "total_downtime_hours": 14.5,
        "last_completed_at": "2026-06-05T00:00:00Z",
        "overdue_preventive_tasks": 1,
    }


@pytest.mark.anyio
async def test_summary_covers_the_whole_history_whatever_the_limit(client: Client) -> None:
    full = await client.call_tool("get_maintenance_history", {"asset_tag": "BFP-101"})
    first = await client.call_tool("get_maintenance_history", {"asset_tag": "BFP-101", "limit": 1})

    limited = first.structured_content
    assert [order["work_order_id"] for order in limited["work_orders"]] == ["WO-2026-0317"]
    assert limited["summary"] == {**full.structured_content["summary"], "returned_work_orders": 1}
    assert limited["summary"]["completed_work_orders"] == 4
    assert limited["summary"]["total_downtime_hours"] == 14.5


@pytest.mark.anyio
async def test_history_respects_the_period(client: Client) -> None:
    result = await client.call_tool(
        "get_maintenance_history",
        {"asset_tag": "BFP-101", "since": "2026-06-01T00:00:00Z"},
    )

    assert result.structured_content["summary"]["total_work_orders"] == 2


@pytest.mark.anyio
async def test_a_period_without_an_offset_is_read_as_utc(client: Client) -> None:
    with_offset = await client.call_tool(
        "get_maintenance_history", {"asset_tag": "BFP-101", "since": "2026-05-01T00:00:00Z"}
    )
    without_offset = await client.call_tool(
        "get_maintenance_history", {"asset_tag": "BFP-101", "since": "2026-05-01T00:00:00"}
    )

    assert not without_offset.is_error
    assert without_offset.structured_content == with_offset.structured_content


@pytest.mark.anyio
async def test_unknown_asset_maps_to_not_found(client: Client) -> None:
    result = await client.call_tool("get_maintenance_history", {"asset_tag": "GHOST-1"})

    error = error_of(result)
    assert error["code"] == "NOT_FOUND"
    assert "GHOST-1" in error["message"]
    assert error["retryable"] is False


@pytest.mark.anyio
async def test_search_reports_paging(client: Client) -> None:
    result = await client.call_tool(
        "search_work_orders", {"status": ["open", "in_progress", "on_hold"], "limit": 2}
    )

    found = result.structured_content
    assert len(found["work_orders"]) == 2
    assert found["total"] > 2
    assert found["has_more"] is True


@pytest.mark.anyio
async def test_search_rejects_a_sort_field_outside_the_allow_list(client: Client) -> None:
    result = await client.call_tool(
        "search_work_orders", {"sort_by": "created_at; DROP TABLE work_orders"}
    )

    assert error_of(result)["code"] == "INVALID_ARGUMENT"


@pytest.mark.anyio
async def test_get_work_order_and_its_not_found_case(client: Client) -> None:
    found = await client.call_tool("get_work_order", {"work_order_id": "WO-2026-0298"})
    missing = await client.call_tool("get_work_order", {"work_order_id": "WO-1999-0001"})

    assert found.structured_content["work_type"] == "predictive"
    assert error_of(missing)["code"] == "NOT_FOUND"


@pytest.mark.anyio
async def test_draft_shows_duplicates_and_stores_nothing(
    client: Client, repository: MaintenanceRepository
) -> None:
    before = repository.search_work_orders()[1]

    result = await client.call_tool("draft_work_order", WORK_ORDER)

    draft = result.structured_content
    assert draft["stored"] is False
    assert draft["draft"]["asset_name"] == "Boiler Feed Pump 101"
    assert draft["draft"]["requested_by"] == "operations-copilot"
    assert [order["work_order_id"] for order in draft["open_work_orders_on_asset"]] == [
        "WO-2026-0317"
    ]
    assert "1 unfinished work order(s) already exist on BFP-101" in draft["warnings"][0]
    assert repository.search_work_orders()[1] == before


@pytest.mark.anyio
async def test_draft_validates_its_fields(client: Client) -> None:
    result = await client.call_tool(
        "draft_work_order", {**WORK_ORDER, "title": "x", "priority": "whenever"}
    )

    error = error_of(result)
    assert error["code"] == "INVALID_ARGUMENT"
    assert {detail["field"] for detail in error["details"]} == {"title", "priority"}


@pytest.mark.anyio
async def test_create_without_approval_writes_nothing(
    client: Client, repository: MaintenanceRepository
) -> None:
    before = repository.search_work_orders()[1]

    result = await client.call_tool("create_work_order", WORK_ORDER)

    assert error_of(result)["code"] == "APPROVAL_REQUIRED"
    assert repository.search_work_orders()[1] == before


@pytest.mark.anyio
async def test_create_with_approval_stores_the_work_order(
    client: Client, repository: MaintenanceRepository
) -> None:
    token = ApprovalSigner(SIGNING_KEY).issue(
        "maintenance-workorders.create_work_order", WORK_ORDER
    )

    result = await client.call_tool("create_work_order", {**WORK_ORDER, "approval": token})

    created = result.structured_content
    assert created["work_order_id"] == "WO-2026-0323"
    assert created["status"] == "open"
    assert repository.get_work_order("WO-2026-0323").title == "Clean suction strainer"


@pytest.mark.anyio
async def test_approval_for_one_work_order_cannot_create_another(
    client: Client, repository: MaintenanceRepository
) -> None:
    before = repository.search_work_orders()[1]
    token = ApprovalSigner(SIGNING_KEY).issue(
        "maintenance-workorders.create_work_order", WORK_ORDER
    )

    result = await client.call_tool(
        "create_work_order", {**WORK_ORDER, "priority": "emergency", "approval": token}
    )

    assert error_of(result)["code"] == "APPROVAL_INVALID"
    assert repository.search_work_orders()[1] == before


def test_server_refuses_to_start_without_a_signing_key(
    repository: MaintenanceRepository,
) -> None:
    with pytest.raises(ValueError, match="at least 16 bytes"):
        build_server(repository, "")


def test_settings_read_shared_and_prefixed_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAINTENANCE_MCP_PORT", "9555")
    monkeypatch.setenv("MAINTENANCE_MCP_AUTH_TOKEN", "t0ken")
    monkeypatch.setenv("MAINTENANCE_DB_PATH", IN_MEMORY)
    monkeypatch.setenv("MAINTENANCE_REFERENCE_TIME", "2026-01-15T00:00:00Z")
    monkeypatch.setenv("APPROVAL_SIGNING_KEY", SIGNING_KEY)

    settings = MaintenanceMcpSettings()

    assert settings.port == 9555
    assert settings.auth_token.get_secret_value() == "t0ken"
    assert settings.approval_signing_key.get_secret_value() == SIGNING_KEY
    assert settings.resolved_reference_time() == datetime(2026, 1, 15, tzinfo=UTC)
    assert "t0ken" not in repr(settings)
    repository = build_repository(settings)
    assert repository.get_work_order("WO-2026-0231").status == "completed"
    repository.close()


def test_reference_time_now_follows_the_wall_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAINTENANCE_REFERENCE_TIME", "now")

    resolved = MaintenanceMcpSettings().resolved_reference_time()

    assert abs((datetime.now(UTC) - resolved).total_seconds()) < 5


def test_a_server_following_the_wall_clock_dates_new_work_orders_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAINTENANCE_REFERENCE_TIME", "now")
    monkeypatch.setenv("MAINTENANCE_DB_PATH", IN_MEMORY)
    settings = MaintenanceMcpSettings()
    repository = build_repository(settings)
    try:
        created = repository.create_work_order(
            NewWorkOrder(
                asset_tag="BFP-101",
                title="Clean suction strainer",
                description="Strainer differential pressure above 0.5 bar.",
                work_type="corrective",
                priority="high",
                requested_by="operations-copilot",
            )
        )
    finally:
        repository.close()

    assert settings.follows_wall_clock()
    assert abs((datetime.now(UTC) - created.created_at).total_seconds()) < 5
