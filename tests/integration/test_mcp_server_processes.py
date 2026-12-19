"""Each MCP server runs on its own, as a separate process, over stdio.

These tests start a server exactly as an MCP host would: `python -m <package>
--transport stdio`, with its configuration in the environment. A real MCP
client then discovers and calls its tools across the process boundary. They
prove that every server is independently runnable and that the stdio
transport works, in addition to the HTTP transport used by the composed system.
"""

import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

SIGNING_KEY = "process-test-signing-key-00001"


def server_process(module: str, environment: dict[str, str]) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", module, "--transport", "stdio"],
        env={"LOG_LEVEL": "WARNING", **environment},
    )


@pytest.mark.anyio
async def test_maintenance_server_runs_standalone_over_stdio() -> None:
    parameters = server_process(
        "maintenance_mcp",
        {"MAINTENANCE_DB_PATH": ":memory:", "APPROVAL_SIGNING_KEY": SIGNING_KEY},
    )

    async with Client(parameters) as client:
        tools = (await client.list_tools()).tools
        history = await client.call_tool("get_maintenance_history", {"asset_tag": "BFP-101"})
        refused = await client.call_tool(
            "create_work_order",
            {
                "asset_tag": "BFP-101",
                "title": "Clean suction strainer",
                "description": "Differential pressure above the limit.",
                "work_type": "corrective",
                "priority": "high",
            },
        )

    assert [tool.name for tool in tools] == [
        "get_maintenance_history",
        "search_work_orders",
        "get_work_order",
        "draft_work_order",
        "create_work_order",
    ]
    assert history.structured_content["asset"]["asset_name"] == "Boiler Feed Pump 101"
    assert refused.is_error
    assert refused.structured_content["error"]["code"] == "APPROVAL_REQUIRED"


@pytest.mark.anyio
async def test_issue_server_runs_standalone_over_stdio(tmp_path: Path) -> None:
    parameters = server_process(
        "issues_mcp",
        {
            "ISSUES_LOCAL_STORE_PATH": str(tmp_path / "issues.json"),
            "APPROVAL_SIGNING_KEY": SIGNING_KEY,
            "GITHUB_TOKEN": "",
            "GITHUB_REPOSITORY": "",
        },
    )

    async with Client(parameters) as client:
        tools = (await client.list_tools()).tools
        draft = await client.call_tool(
            "draft_issue",
            {"title": "Recurring alarms on BFP-101", "summary": "Low Suction Pressure recurs."},
        )

    assert [tool.name for tool in tools] == ["draft_issue", "search_issues", "create_issue"]
    assert draft.structured_content["tracker"] == "local"
    assert draft.structured_content["stored"] is False
    assert not (tmp_path / "issues.json").exists()


@pytest.mark.anyio
async def test_alarm_server_runs_standalone_and_reports_an_unreachable_api() -> None:
    parameters = server_process(
        "alarm_mcp",
        {
            "ALARM_API_BASE_URL": "http://127.0.0.1:9",
            "ALARM_API_TOKEN": "unused",
            "ALARM_API_MAX_ATTEMPTS": "2",
            "ALARM_API_RETRY_BASE_DELAY_SECONDS": "0",
            "ALARM_API_TIMEOUT_SECONDS": "2",
        },
    )

    async with Client(parameters) as client:
        tools = (await client.list_tools()).tools
        result = await client.call_tool("search_assets", {"query": "pump"})

    assert len(tools) == 15
    assert result.is_error
    error = result.structured_content["error"]
    assert error["code"] in ("UPSTREAM_UNAVAILABLE", "UPSTREAM_TIMEOUT")
    assert error["retryable"] is True
    assert result.meta is not None
    assert result.meta["attempts"] == 2
