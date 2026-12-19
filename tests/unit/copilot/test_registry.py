"""Tests for the tool registry: discovery, schema checks and failure handling."""

import json
from pathlib import Path
from typing import Any

import anyio
import mcp_types as types
import pytest
from mcp.server import Server
from pydantic import BaseModel, ConfigDict, Field

from copilot.registry.config import ServerConfigError, load_server_configs
from copilot.registry.registry import ToolRegistry, classify_failure
from opskit.approval import ApprovalSigner, InMemoryNonceStore
from opskit.errors import ErrorCode, ToolError
from opskit.mcpkit import ApprovalGate, McpToolServer, ToolCall, ToolSpec
from opskit.retry import RetryPolicy
from opskit.tracing import TraceContext
from support.mcp import config_for, in_process_factory

TRACE = TraceContext(trace_id="trace-reg-1", request_id="req-1", conversation_id="conv-1")
SIGNING_KEY = "registry-test-signing-key-0001"


class LookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    limit: int = Field(default=5, ge=1, le=10)


class LookupOutput(BaseModel):
    matches: list[str]
    trace_id: str
    client_id: str | None


class Behaviour:
    """Scripted behaviour of the test tools, adjustable per test."""

    def __init__(self) -> None:
        self.failures_before_success = 0
        self.delay_seconds = 0.0
        self.calls = 0
        self.writes: list[str] = []

    async def lookup(self, arguments: LookupInput, call: ToolCall) -> LookupOutput:
        self.calls += 1
        if self.delay_seconds:
            await anyio.sleep(self.delay_seconds)
        if self.calls <= self.failures_before_success:
            raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "source system is down", attempts=3)
        call.upstream_status = 200
        return LookupOutput(
            matches=[arguments.name] * arguments.limit,
            trace_id=call.trace.trace_id,
            client_id=call.trace.client_id,
        )

    async def missing(self, _arguments: LookupInput, _call: ToolCall) -> LookupOutput:
        self.calls += 1
        raise ToolError(ErrorCode.NOT_FOUND, "no such thing", upstream_status=404)

    async def write(self, arguments: LookupInput, _call: ToolCall) -> LookupOutput:
        self.calls += 1
        self.writes.append(arguments.name)
        raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "store is down")


def spec(name: str, handler: Any, **options: Any) -> ToolSpec[LookupInput, LookupOutput]:
    return ToolSpec(
        name=name,
        title=name.title(),
        description=f"Test tool {name}.",
        input_model=LookupInput,
        output_model=LookupOutput,
        handler=handler,
        **options,
    )


def broken_output_server() -> Server[Any]:
    """A server whose tool returns content that violates its own output schema."""
    tool = types.Tool(
        name="broken",
        description="Returns the wrong shape.",
        input_schema={"type": "object", "properties": {}},
        output_schema={
            "type": "object",
            "properties": {"count": {"type": "integer"}},
            "required": ["count"],
        },
        annotations=types.ToolAnnotations(read_only_hint=True),
    )

    async def list_tools(_context: Any, _params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[tool])

    async def call_tool(_context: Any, _params: Any) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="{}")],
            structured_content={"count": "not a number"},
        )

    return Server("broken-server", version="0.1", on_list_tools=list_tools, on_call_tool=call_tool)


@pytest.fixture
def behaviour() -> Behaviour:
    return Behaviour()


@pytest.fixture
def servers(behaviour: Behaviour) -> dict[str, Server[Any]]:
    primary = McpToolServer(
        "primary",
        "1.0.0",
        "Primary test server.",
        [
            spec("lookup", behaviour.lookup),
            spec("missing", behaviour.missing),
            spec(
                "write",
                behaviour.write,
                read_only=False,
                requires_approval=True,
                idempotent=False,
            ),
        ],
        ApprovalGate(ApprovalSigner(SIGNING_KEY), InMemoryNonceStore()),
    )
    return {"primary": primary.server, "broken": broken_output_server()}


def make_registry(servers: dict[str, Server[Any]], **options: Any) -> ToolRegistry:
    async def no_sleep(_seconds: float) -> None:
        return None

    defaults: dict[str, Any] = {
        "client_factory": in_process_factory(servers),
        "retry_policy": RetryPolicy(max_attempts=3, base_delay_seconds=0.01, jitter_ratio=0.0),
        "sleep": no_sleep,
    }
    return ToolRegistry(
        [config_for("primary"), config_for("broken"), config_for("offline")],
        **{**defaults, **options},
    )


# --- discovery --------------------------------------------------------------


@pytest.mark.anyio
async def test_discovery_reads_tools_and_schemas_from_every_server(
    servers: dict[str, Server[Any]],
) -> None:
    registry = make_registry(servers)

    discovered = {server.name: server for server in await registry.refresh()}

    primary = discovered["primary"]
    assert primary.status == "available"
    assert primary.server_version == "1.0.0"
    assert primary.instructions == "Primary test server."
    assert primary.protocol_version is not None
    assert [tool.name for tool in primary.tools] == ["lookup", "missing", "write"]
    lookup = primary.tools[0]
    assert lookup.qualified_name == "primary.lookup"
    assert lookup.input_schema["required"] == ["name"]
    assert lookup.output_schema is not None
    assert lookup.read_only is True
    assert lookup.requires_approval is False
    write = primary.tools[2]
    assert write.read_only is False
    assert write.requires_approval is True
    assert "approval" in write.input_schema["properties"]


@pytest.mark.anyio
async def test_unreachable_server_is_recorded_and_the_rest_stay_usable(
    servers: dict[str, Server[Any]],
) -> None:
    registry = make_registry(servers)

    discovered = {server.name: server for server in await registry.refresh()}

    assert discovered["offline"].status == "unavailable"
    assert discovered["offline"].error == "The MCP server could not be reached."
    assert discovered["offline"].tools == []
    assert {tool.server for tool in registry.catalog()} == {"primary", "broken"}
    assert registry.find_tool("offline", "anything") is None
    assert registry.find_tool("primary", "lookup") is not None


@pytest.mark.anyio
async def test_ensure_fresh_reprobes_while_a_server_is_unavailable(
    servers: dict[str, Server[Any]], behaviour: Behaviour
) -> None:
    available = {"primary": servers["primary"]}
    registry = ToolRegistry(
        [config_for("primary"), config_for("late")], client_factory=in_process_factory(available)
    )
    await registry.ensure_fresh(max_age_seconds=3600)
    assert registry.find_tool("late", "lookup") is None

    available["late"] = McpToolServer("late", "1", "", [spec("lookup", behaviour.lookup)]).server
    await registry.ensure_fresh(max_age_seconds=3600)

    assert registry.find_tool("late", "lookup") is not None


@pytest.mark.anyio
async def test_ensure_fresh_does_nothing_when_discovery_is_recent(
    servers: dict[str, Server[Any]],
) -> None:
    calls = 0
    inner = in_process_factory({"primary": servers["primary"]})

    def counting(config: Any) -> Any:
        nonlocal calls
        calls += 1
        return inner(config)

    registry = ToolRegistry([config_for("primary")], client_factory=counting)

    await registry.ensure_fresh(max_age_seconds=3600)
    await registry.ensure_fresh(max_age_seconds=3600)

    assert calls == 1


@pytest.mark.anyio
async def test_explain_missing_distinguishes_the_three_cases(
    servers: dict[str, Server[Any]],
) -> None:
    registry = make_registry(servers)
    await registry.refresh()

    assert registry.explain_missing("nowhere", "x") == "MCP server 'nowhere' is not configured."
    assert registry.explain_missing("offline", "x").startswith(
        "MCP server 'offline' is unavailable"
    )
    assert registry.explain_missing("primary", "x") == "MCP server 'primary' has no tool named 'x'."


# --- invocation -------------------------------------------------------------


@pytest.mark.anyio
async def test_successful_call_returns_output_and_propagates_trace_metadata(
    servers: dict[str, Server[Any]],
) -> None:
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool("primary", "lookup", {"name": "pump", "limit": 2}, TRACE)

    assert outcome.ok
    assert outcome.output == {
        "matches": ["pump", "pump"],
        "trace_id": "trace-reg-1",
        "client_id": "operations-copilot",
    }
    assert outcome.attempts == 1
    assert outcome.server_meta["trace_id"] == "trace-reg-1"
    assert outcome.server_meta["server"] == "primary"
    assert outcome.server_meta["upstream_status"] == 200
    assert outcome.duration_ms > 0


@pytest.mark.anyio
async def test_invalid_arguments_are_rejected_before_any_call(
    servers: dict[str, Server[Any]], behaviour: Behaviour
) -> None:
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool(
        "primary", "lookup", {"limit": 99, "unexpected": True}, TRACE
    )

    assert not outcome.ok
    assert outcome.error is not None
    assert outcome.error.code == "INVALID_ARGUMENT"
    assert outcome.error.details is not None
    messages = " | ".join(detail["message"] for detail in outcome.error.details)
    assert "'name' is a required property" in messages
    assert "99 is greater than the maximum of 10" in messages
    assert "unexpected" in messages
    assert outcome.attempts == 0
    assert behaviour.calls == 0


@pytest.mark.anyio
async def test_missing_tool_is_reported_without_a_call(servers: dict[str, Server[Any]]) -> None:
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool("primary", "does_not_exist", {}, TRACE)

    assert outcome.error is not None
    assert outcome.error.code == "TOOL_NOT_FOUND"
    assert outcome.error.retryable is False


@pytest.mark.anyio
async def test_call_to_an_unavailable_server_is_reported(servers: dict[str, Server[Any]]) -> None:
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool("offline", "lookup", {"name": "x"}, TRACE)

    assert outcome.error is not None
    assert outcome.error.code == "SERVER_UNAVAILABLE"
    assert "unavailable" in outcome.error.message


@pytest.mark.anyio
async def test_retryable_tool_error_is_retried_until_it_succeeds(
    servers: dict[str, Server[Any]], behaviour: Behaviour
) -> None:
    behaviour.failures_before_success = 2
    retries: list[tuple[int, str]] = []
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool(
        "primary",
        "lookup",
        {"name": "pump"},
        TRACE,
        on_retry=lambda attempt, error, _delay: retries.append((attempt, error.code)),
    )

    assert outcome.ok
    assert outcome.attempts == 3
    assert retries == [(1, "UPSTREAM_UNAVAILABLE"), (2, "UPSTREAM_UNAVAILABLE")]


@pytest.mark.anyio
async def test_retries_stop_at_the_limit_and_the_last_error_is_returned(
    servers: dict[str, Server[Any]], behaviour: Behaviour
) -> None:
    behaviour.failures_before_success = 99
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool("primary", "lookup", {"name": "pump"}, TRACE)

    assert not outcome.ok
    assert outcome.error is not None
    assert outcome.error.code == "UPSTREAM_UNAVAILABLE"
    assert outcome.error.retryable is True
    assert outcome.attempts == 3
    assert outcome.server_meta["attempts"] == 3
    assert behaviour.calls == 3


@pytest.mark.anyio
async def test_permanent_tool_error_is_not_retried(
    servers: dict[str, Server[Any]], behaviour: Behaviour
) -> None:
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool("primary", "missing", {"name": "x"}, TRACE)

    assert outcome.error is not None
    assert outcome.error.code == "NOT_FOUND"
    assert outcome.error.upstream_status == 404
    assert outcome.attempts == 1
    assert behaviour.calls == 1


@pytest.mark.anyio
async def test_write_tool_is_never_retried(
    servers: dict[str, Server[Any]], behaviour: Behaviour
) -> None:
    registry = make_registry(servers)
    await registry.refresh()
    arguments = {"name": "work order"}
    token = ApprovalSigner(SIGNING_KEY).issue("primary.write", arguments)

    outcome = await registry.call_tool("primary", "write", {**arguments, "approval": token}, TRACE)

    assert outcome.error is not None
    assert outcome.error.retryable is True
    assert outcome.attempts == 1
    assert behaviour.writes == ["work order"]


@pytest.mark.anyio
async def test_slow_tool_times_out(servers: dict[str, Server[Any]], behaviour: Behaviour) -> None:
    behaviour.delay_seconds = 1.0
    registry = make_registry(
        servers, call_timeout_seconds=0.05, retry_policy=RetryPolicy(max_attempts=1)
    )
    await registry.refresh()

    outcome = await registry.call_tool("primary", "lookup", {"name": "pump"}, TRACE)

    assert outcome.error is not None
    assert outcome.error.code == "TIMEOUT"
    assert outcome.error.retryable is True


@pytest.mark.anyio
async def test_result_that_breaks_the_output_schema_is_reported(
    servers: dict[str, Server[Any]],
) -> None:
    registry = make_registry(servers)
    await registry.refresh()

    outcome = await registry.call_tool("broken", "broken", {}, TRACE)

    assert outcome.error is not None
    assert outcome.error.code == "INVALID_OUTPUT"


@pytest.mark.anyio
async def test_server_going_down_after_discovery_is_marked_unavailable(
    servers: dict[str, Server[Any]],
) -> None:
    live = dict(servers)
    registry = ToolRegistry(
        [config_for("primary")],
        client_factory=in_process_factory(live),
        retry_policy=RetryPolicy(max_attempts=2, base_delay_seconds=0.0),
    )
    await registry.refresh()
    del live["primary"]

    outcome = await registry.call_tool("primary", "lookup", {"name": "pump"}, TRACE)

    assert outcome.error is not None
    assert outcome.error.code == "SERVER_UNAVAILABLE"
    assert outcome.attempts == 2
    assert registry.servers()[0].status == "unavailable"
    assert registry.catalog() == []


def test_unexpected_failures_are_classified_as_protocol_errors() -> None:
    error = classify_failure(ExceptionGroup("group", [KeyError("boom")]))

    assert error.code == "PROTOCOL_ERROR"
    assert "KeyError" in error.message
    assert error.retryable is False


# --- configuration ----------------------------------------------------------


def write_config(path: Path, servers: list[dict[str, str]]) -> Path:
    path.write_text(json.dumps({"servers": servers}), encoding="utf-8")
    return path


def test_server_list_resolves_urls_and_tokens_from_the_environment(tmp_path: Path) -> None:
    path = write_config(
        tmp_path / "servers.json",
        [
            {
                "name": "a",
                "url_env": "A_URL",
                "default_url": "http://a/mcp",
                "token_env": "A_TOKEN",
            },
            {"name": "b", "url_env": "B_URL", "default_url": "http://b/mcp"},
        ],
    )

    configs = load_server_configs(path, {"A_URL": "http://override/mcp", "A_TOKEN": "s3cret"})

    assert [(config.name, config.url, config.token) for config in configs] == [
        ("a", "http://override/mcp", "s3cret"),
        ("b", "http://b/mcp", ""),
    ]
    assert "s3cret" not in repr(configs[0])


def test_bundled_server_list_declares_the_three_servers() -> None:
    from copilot.settings import DEFAULT_SERVERS_CONFIG

    configs = load_server_configs(DEFAULT_SERVERS_CONFIG, {})

    assert [config.name for config in configs] == [
        "alarm-management",
        "maintenance-workorders",
        "issue-tracker",
    ]


@pytest.mark.parametrize(
    "content",
    ["not json", "{}", '{"servers": [{"name": "a"}]}'],
)
def test_malformed_server_list_is_reported(tmp_path: Path, content: str) -> None:
    path = tmp_path / "servers.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(ServerConfigError):
        load_server_configs(path, {})


def test_missing_server_list_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ServerConfigError):
        load_server_configs(tmp_path / "absent.json", {})


def test_duplicate_server_names_are_refused(tmp_path: Path) -> None:
    entry = {"name": "a", "url_env": "A_URL", "default_url": "http://a/mcp"}
    path = write_config(tmp_path / "servers.json", [entry, entry])

    with pytest.raises(ServerConfigError, match="duplicate"):
        load_server_configs(path, {})


@pytest.mark.anyio
async def test_runs_that_start_together_share_one_discovery(
    servers: dict[str, Server[Any]],
) -> None:
    calls = 0
    inner = in_process_factory({"primary": servers["primary"]})

    def counting(config: Any) -> Any:
        nonlocal calls
        calls += 1
        return inner(config)

    registry = ToolRegistry([config_for("primary")], client_factory=counting)

    async with anyio.create_task_group() as group:
        for _ in range(5):
            group.start_soon(registry.ensure_fresh, 3600)

    assert calls == 1
    assert registry.find_tool("primary", "lookup") is not None
