"""The copilot's MCP client over a real HTTP socket.

The unit tests of the registry connect to servers in memory. These tests go
through the streamable HTTP transport, where the HTTP client has timeouts of
its own, and prove that the configured tool call timeout is the one in force.
"""

from collections.abc import Iterator

import anyio
import pytest
from pydantic import BaseModel, ConfigDict, Field

from copilot.registry.config import McpServerConfig
from copilot.registry.registry import TIMEOUT, ToolRegistry
from opskit.mcpkit import McpToolServer, ToolCall, ToolSpec
from opskit.mcpkit.http import create_http_app
from opskit.retry import RetryPolicy
from opskit.tracing import TraceContext
from support.servers import LOCALHOST, serve_in_thread

TOKEN = "slow-server-token-0001"
SERVER = "slow"
TRACE = TraceContext(trace_id="trace-http-1", request_id="req-http-1", conversation_id="c-1")
# Longer than the five seconds an HTTP client waits by default.
SLOW_SECONDS = 5.5


class WaitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seconds: float = Field(ge=0, le=30)


class WaitOutput(BaseModel):
    waited_seconds: float


class Waiter:
    """A tool that takes as long as it is told to, and counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    async def wait(self, arguments: WaitInput, _call: ToolCall) -> WaitOutput:
        self.calls += 1
        await anyio.sleep(arguments.seconds)
        return WaitOutput(waited_seconds=arguments.seconds)


@pytest.fixture(scope="module")
def waiter() -> Waiter:
    return Waiter()


@pytest.fixture(scope="module")
def slow_server(waiter: Waiter) -> Iterator[McpServerConfig]:
    tool_server = McpToolServer(
        SERVER,
        "1.0.0",
        "A server with one slow tool.",
        [
            ToolSpec(
                name="wait",
                title="Wait",
                description="Wait for the given number of seconds.",
                input_model=WaitInput,
                output_model=WaitOutput,
                handler=waiter.wait,
            )
        ],
    )
    app = create_http_app(tool_server, auth_token=TOKEN, host=LOCALHOST)
    with serve_in_thread(app) as url:
        yield McpServerConfig(name=SERVER, url=f"{url}/mcp", token=TOKEN)


@pytest.mark.anyio
async def test_a_tool_slower_than_the_http_default_completes_within_the_call_timeout(
    slow_server: McpServerConfig, waiter: Waiter
) -> None:
    registry = ToolRegistry([slow_server], call_timeout_seconds=20.0)
    await registry.refresh()
    waiter.calls = 0

    outcome = await registry.call_tool(SERVER, "wait", {"seconds": SLOW_SECONDS}, TRACE)

    assert outcome.ok
    assert outcome.output == {"waited_seconds": SLOW_SECONDS}
    assert outcome.attempts == 1
    assert waiter.calls == 1


@pytest.mark.anyio
async def test_the_call_timeout_ends_a_slower_tool_and_is_reported_as_a_timeout(
    slow_server: McpServerConfig,
) -> None:
    registry = ToolRegistry(
        [slow_server], call_timeout_seconds=0.5, retry_policy=RetryPolicy(max_attempts=1)
    )
    await registry.refresh()

    outcome = await registry.call_tool(SERVER, "wait", {"seconds": 3.0}, TRACE)

    assert not outcome.ok
    assert outcome.error is not None
    assert outcome.error.code == TIMEOUT
    assert outcome.error.retryable
    assert outcome.attempts == 1
