"""Tests for the streamable HTTP transport and its bearer authentication."""

from collections.abc import Iterator

import httpx
import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel

from opskit.mcpkit import McpToolServer, ToolCall, ToolSpec
from opskit.mcpkit.http import create_http_app
from opskit.mcpkit.runner import parse_transport_override
from support.servers import serve_in_thread

TOKEN = "transport-test-token"


class PingInput(BaseModel):
    pass


class PingOutput(BaseModel):
    reply: str


async def ping(_arguments: PingInput, _call: ToolCall) -> PingOutput:
    return PingOutput(reply="pong")


@pytest.fixture(scope="module")
def base_url() -> Iterator[str]:
    tool_server = McpToolServer(
        "http-test-server",
        "0.0.1",
        "",
        [
            ToolSpec(
                name="ping",
                title="Ping",
                description="Answer pong.",
                input_model=PingInput,
                output_model=PingOutput,
                handler=ping,
            )
        ],
    )
    app = create_http_app(tool_server, auth_token=TOKEN, host="127.0.0.1")
    with serve_in_thread(app) as url:
        yield url


def test_health_needs_no_token(base_url: str) -> None:
    response = httpx.get(f"{base_url}/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "server": "http-test-server",
        "version": "0.0.1",
        "tools": 1,
    }


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}]
)
def test_mcp_endpoint_rejects_missing_or_wrong_token(
    base_url: str, headers: dict[str, str]
) -> None:
    response = httpx.post(f"{base_url}/mcp", json={}, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": -32001, "message": "Unauthenticated: missing or invalid bearer token."},
    }


@pytest.mark.anyio
async def test_client_with_token_discovers_and_calls_tools(base_url: str) -> None:
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=10.0) as http_client,
        Client(streamable_http_client(f"{base_url}/mcp", http_client=http_client)) as client,
    ):
        listing = await client.list_tools()
        result = await client.call_tool("ping", {}, meta={"trace_id": "trace-http"})

    assert [tool.name for tool in listing.tools] == ["ping"]
    assert result.structured_content == {"reply": "pong"}
    assert result.meta is not None
    assert result.meta["trace_id"] == "trace-http"


def test_http_transport_refuses_to_start_without_a_token() -> None:
    tool_server = McpToolServer("s", "1", "", [])

    with pytest.raises(ValueError, match="bearer token is required"):
        create_http_app(tool_server, auth_token="", host="127.0.0.1")


def test_the_shutdown_hook_runs_once_when_the_application_stops() -> None:
    closed: list[str] = []

    async def close() -> None:
        closed.append("closed")

    app = create_http_app(
        McpToolServer("s", "1", "", []), auth_token=TOKEN, host="127.0.0.1", on_shutdown=close
    )

    with serve_in_thread(app) as url:
        assert httpx.get(f"{url}/health").status_code == 200
        assert closed == []

    assert closed == ["closed"]


def test_transport_flag_overrides_the_configured_default() -> None:
    assert parse_transport_override([], "http") == "http"
    assert parse_transport_override(["--transport", "stdio"], "http") == "stdio"
