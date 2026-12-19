"""The tool registry: the copilot's MCP client.

The registry does three things.

* **Discovery.** It connects to every configured MCP server, lists the tools
  and keeps their names, descriptions and schemas. A server that cannot be
  reached is recorded as unavailable; the others remain usable.
* **Schema-aware invocation.** Before a tool is called, its arguments are
  checked against the input schema the server advertised. After the call the
  MCP SDK checks the structured result against the output schema.
* **Failure handling.** Timeouts, unreachable servers, rejected credentials,
  unknown tools and malformed results are each reported as a ``StepError``
  with a distinct code. Read-only tools are retried on transient failures;
  tools that write are never retried.

Each call opens its own short-lived connection. The servers are stateless, so
nothing is lost by this, and a server that restarts between two calls needs
no special handling.
"""

import time
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import anyio
import httpx2
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, best_match
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from mcp_types import CallToolResult, Tool

from copilot.domain.run import StepError
from copilot.domain.tools import ServerDescriptor, ToolDescriptor
from copilot.registry.config import McpServerConfig
from opskit.logging import get_logger
from opskit.retry import Retryer, RetryPolicy, Sleep
from opskit.timeutil import utc_now
from opskit.tracing import TraceContext

logger = get_logger(__name__)

type ClientFactory = Callable[[McpServerConfig], AbstractAsyncContextManager[Client]]
type RetryCallback = Callable[[int, StepError, float], None]

SERVER_UNAVAILABLE = "SERVER_UNAVAILABLE"
SERVER_AUTH_FAILED = "SERVER_AUTH_FAILED"
TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
TIMEOUT = "TIMEOUT"
INVALID_ARGUMENT = "INVALID_ARGUMENT"
INVALID_OUTPUT = "INVALID_OUTPUT"
PROTOCOL_ERROR = "PROTOCOL_ERROR"

# One tool call may involve several upstream attempts inside the MCP server
# (three attempts of ten seconds each plus back-off for the alarm API), so the
# limit the copilot applies has to be longer than that whole sequence.
DEFAULT_CALL_TIMEOUT_SECONDS = 45.0
_MILLISECONDS = 1000.0
_UNKNOWN_TOOL_PREFIX = "Unknown tool"
_AUTH_STATUSES = frozenset({401, 403})
# The JSON-RPC error code with which the MCP servers of this project answer a
# request that carries no valid bearer token.
_UNAUTHENTICATED_RPC_CODE = -32001
_MAX_VALIDATION_DETAILS = 10


@dataclass(frozen=True, slots=True)
class ToolCallOutcome:
    """How one tool invocation ended.

    Attributes:
        ok: True when the tool returned a result that is not an error.
        output: The structured result when ``ok``.
        error: Why the call failed when not ``ok``.
        attempts: Calls made from the copilot to the MCP server.
        server_meta: Execution metadata reported by the server: trace
            identifier, duration, upstream status and upstream attempts.
        duration_ms: Wall-clock time of the invocation, including retries.
    """

    ok: bool
    output: Any = None
    error: StepError | None = None
    attempts: int = 0
    server_meta: dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0


class _AttemptFailedError(Exception):
    """One attempt failed; carries the outcome so the retry loop can decide."""

    def __init__(self, outcome: ToolCallOutcome) -> None:
        super().__init__(outcome.error.message if outcome.error else "tool call failed")
        self.outcome = outcome


def http_client_factory(
    timeout_seconds: float, *, connect_timeout_seconds: float = 5.0
) -> ClientFactory:
    """Return a factory that connects over streamable HTTP with bearer authentication.

    Args:
        timeout_seconds: How long the HTTP client waits for a response. It
            must be the tool call timeout: the HTTP client's own default is
            shorter and would end a slow tool call before the configured
            limit is reached.
        connect_timeout_seconds: How long establishing the connection may take.
    """
    timeout = httpx2.Timeout(timeout_seconds, connect=connect_timeout_seconds)

    @asynccontextmanager
    async def open_client(config: McpServerConfig) -> AsyncIterator[Client]:
        headers = {"Authorization": f"Bearer {config.token}"} if config.token else {}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=timeout) as http_client,
            Client(streamable_http_client(config.url, http_client=http_client)) as client,
        ):
            yield client

    return open_client


class ToolRegistry:
    """Discovers MCP tools across servers and invokes them."""

    def __init__(
        self,
        servers: Sequence[McpServerConfig],
        *,
        client_factory: ClientFactory | None = None,
        call_timeout_seconds: float = DEFAULT_CALL_TIMEOUT_SECONDS,
        discovery_timeout_seconds: float = 10.0,
        retry_policy: RetryPolicy | None = None,
        client_id: str = "operations-copilot",
        sleep: Sleep = anyio.sleep,
    ) -> None:
        self._configs = {config.name: config for config in servers}
        self._client_factory = (
            client_factory
            if client_factory is not None
            else http_client_factory(call_timeout_seconds)
        )
        self._call_timeout = call_timeout_seconds
        self._discovery_timeout = discovery_timeout_seconds
        self._retry_policy = (
            retry_policy if retry_policy is not None else RetryPolicy(max_attempts=2)
        )
        self._client_id = client_id
        self._sleep = sleep
        self._servers: dict[str, ServerDescriptor] = {}
        self._refreshed_at: float | None = None
        self._refresh_lock = anyio.Lock()

    # --- discovery ----------------------------------------------------------

    async def refresh(self) -> list[ServerDescriptor]:
        """Run discovery against every configured server and return the result."""
        async with self._refresh_lock:
            return await self._refresh()

    async def ensure_fresh(self, max_age_seconds: float) -> None:
        """Repeat discovery when it never ran, is old, or a server was unavailable.

        Re-probing unavailable servers before each run is what lets a server
        that came back be used again without restarting the copilot. Runs that
        start together share one discovery: staleness is checked again once
        the lock is held, so a run that waited for another's discovery does
        not repeat it.
        """
        if not self._is_stale(max_age_seconds):
            return
        async with self._refresh_lock:
            if self._is_stale(max_age_seconds):
                await self._refresh()

    def _is_stale(self, max_age_seconds: float) -> bool:
        return (
            self._refreshed_at is None
            or time.monotonic() - self._refreshed_at > max_age_seconds
            or any(server.status == "unavailable" for server in self._servers.values())
        )

    async def _refresh(self) -> list[ServerDescriptor]:
        """Discover every server. The caller holds the refresh lock."""
        discovered: dict[str, ServerDescriptor] = {}

        async def discover(config: McpServerConfig) -> None:
            discovered[config.name] = await self._discover(config)

        async with anyio.create_task_group() as group:
            for config in self._configs.values():
                group.start_soon(discover, config)
        self._servers = {name: discovered[name] for name in self._configs}
        self._refreshed_at = time.monotonic()
        logger.info(
            "mcp_discovery_completed",
            servers={
                name: {"status": server.status, "tools": len(server.tools)}
                for name, server in self._servers.items()
            },
        )
        return list(self._servers.values())

    def servers(self) -> list[ServerDescriptor]:
        """Return the servers as of the last discovery."""
        return list(self._servers.values())

    def catalog(self) -> list[ToolDescriptor]:
        """Return every tool of every available server."""
        return [
            tool
            for server in self._servers.values()
            if server.status == "available"
            for tool in server.tools
        ]

    def find_tool(self, server: str, tool: str) -> ToolDescriptor | None:
        """Return the descriptor of ``server.tool``, or None when it is not usable."""
        descriptor = self._servers.get(server)
        if descriptor is None or descriptor.status != "available":
            return None
        return next((item for item in descriptor.tools if item.name == tool), None)

    def explain_missing(self, server: str, tool: str) -> str:
        """Say why ``server.tool`` cannot be used, in words a user can act on."""
        descriptor = self._servers.get(server)
        if descriptor is None:
            return f"MCP server '{server}' is not configured."
        if descriptor.status != "available":
            return f"MCP server '{server}' is unavailable: {descriptor.error or 'unknown reason'}"
        return f"MCP server '{server}' has no tool named '{tool}'."

    async def _discover(self, config: McpServerConfig) -> ServerDescriptor:
        try:
            with anyio.fail_after(self._discovery_timeout):
                async with self._client_factory(config) as client:
                    tools: list[Tool] = []
                    cursor: str | None = None
                    while True:
                        page = await client.list_tools(cursor=cursor, cache_mode="refresh")
                        tools.extend(page.tools)
                        cursor = page.next_cursor
                        if cursor is None:
                            break
                    info = client.server_info
                    return ServerDescriptor(
                        name=config.name,
                        url=config.url,
                        status="available",
                        protocol_version=client.protocol_version,
                        server_version=info.version if info is not None else None,
                        instructions=client.instructions,
                        tools=[_to_descriptor(config.name, tool) for tool in tools],
                        checked_at=utc_now(),
                    )
        except Exception as failure:
            # Any failure to discover means the same thing to the caller: the
            # server is unavailable. Cancellation is not an Exception and passes.
            error = classify_failure(failure)
            logger.warning(
                "mcp_server_unavailable",
                mcp_server=config.name,
                error_code=error.code,
                reason=error.message,
            )
            return ServerDescriptor(
                name=config.name,
                url=config.url,
                status="unavailable",
                error=error.message,
                checked_at=utc_now(),
            )

    # --- invocation ---------------------------------------------------------

    async def call_tool(
        self,
        server: str,
        tool: str,
        arguments: dict[str, Any],
        trace: TraceContext,
        *,
        on_retry: RetryCallback | None = None,
    ) -> ToolCallOutcome:
        """Invoke ``server.tool`` and report how it went. Never raises for tool failures."""
        started = time.perf_counter()
        descriptor = self.find_tool(server, tool)
        if descriptor is None:
            configured = self._servers.get(server)
            code = (
                SERVER_UNAVAILABLE
                if configured is not None and configured.status != "available"
                else TOOL_NOT_FOUND
            )
            return ToolCallOutcome(
                ok=False,
                error=StepError(
                    code=code,
                    message=self.explain_missing(server, tool),
                    retryable=code == SERVER_UNAVAILABLE,
                ),
            )

        invalid = validate_arguments(descriptor, arguments)
        if invalid is not None:
            return ToolCallOutcome(ok=False, error=invalid)

        policy = self._retry_policy if descriptor.read_only else RetryPolicy(max_attempts=1)
        retryer = Retryer(
            policy,
            lambda error: (
                isinstance(error, _AttemptFailedError)
                and error.outcome.error is not None
                and error.outcome.error.retryable
            ),
            on_retry=lambda attempt, error, delay: self._report_retry(
                descriptor, attempt, error, delay, on_retry
            ),
            sleep=self._sleep,
        )

        async def attempt() -> ToolCallOutcome:
            outcome = await self._call_once(self._configs[server], descriptor, arguments, trace)
            if not outcome.ok:
                raise _AttemptFailedError(outcome)
            return outcome

        try:
            outcome = await retryer.run(attempt)
        except _AttemptFailedError as failed:
            outcome = failed.outcome
            if outcome.error is not None and outcome.error.code == SERVER_UNAVAILABLE:
                self._mark_unavailable(server, outcome.error.message)

        duration_ms = round((time.perf_counter() - started) * _MILLISECONDS, 2)
        logger.info(
            "mcp_tool_call",
            mcp_server=server,
            mcp_tool=tool,
            outcome="ok" if outcome.ok else "error",
            error_code=outcome.error.code if outcome.error else None,
            duration_ms=duration_ms,
            retry_count=retryer.attempts - 1,
        )
        return ToolCallOutcome(
            ok=outcome.ok,
            output=outcome.output,
            error=outcome.error,
            attempts=retryer.attempts,
            server_meta=outcome.server_meta,
            duration_ms=duration_ms,
        )

    async def _call_once(
        self,
        config: McpServerConfig,
        descriptor: ToolDescriptor,
        arguments: dict[str, Any],
        trace: TraceContext,
    ) -> ToolCallOutcome:
        meta = {"client_id": self._client_id, **trace.as_fields()}
        try:
            with anyio.fail_after(self._call_timeout):
                async with self._client_factory(config) as client:
                    result = await client.call_tool(
                        descriptor.name,
                        arguments,
                        read_timeout_seconds=self._call_timeout,
                        meta=meta,  # type: ignore[arg-type]
                    )
        except Exception as failure:
            # Every failure becomes a classified outcome, so one bad tool call
            # cannot abort the run. Cancellation is not an Exception and passes.
            return ToolCallOutcome(ok=False, error=classify_failure(failure))
        return _to_outcome(result)

    def _report_retry(
        self,
        descriptor: ToolDescriptor,
        attempt: int,
        error: Exception,
        delay: float,
        on_retry: RetryCallback | None,
    ) -> None:
        step_error = error.outcome.error if isinstance(error, _AttemptFailedError) else None
        if step_error is None:
            return
        logger.warning(
            "mcp_tool_retry",
            mcp_server=descriptor.server,
            mcp_tool=descriptor.name,
            attempt=attempt,
            error_code=step_error.code,
            delay_seconds=round(delay, 3),
        )
        if on_retry is not None:
            on_retry(attempt, step_error, delay)

    def _mark_unavailable(self, server: str, reason: str) -> None:
        current = self._servers.get(server)
        if current is not None:
            self._servers[server] = current.model_copy(
                update={"status": "unavailable", "error": reason, "checked_at": utc_now()}
            )


def validate_arguments(
    descriptor: ToolDescriptor,
    arguments: dict[str, Any],
    *,
    not_yet_known: frozenset[str] = frozenset(),
) -> StepError | None:
    """Check ``arguments`` against the tool's advertised input schema.

    Args:
        descriptor: The tool.
        arguments: The arguments to check.
        not_yet_known: Required arguments that are supplied later and whose
            absence is therefore not a violation. The approval token of a
            write tool is one: it exists only after a person has approved.

    Returns:
        None when the arguments are valid, otherwise an ``INVALID_ARGUMENT``
        error listing each violation. A schema that is itself invalid is
        reported as ``PROTOCOL_ERROR``, because the server broke its contract.
    """
    schema = descriptor.input_schema
    if not_yet_known:
        required = [name for name in schema.get("required", []) if name not in not_yet_known]
        schema = {**schema, "required": required}
    try:
        validator = Draft202012Validator(schema)
        Draft202012Validator.check_schema(schema)
        violations = sorted(validator.iter_errors(arguments), key=lambda item: list(item.path))
    except SchemaError as error:
        return StepError(
            code=PROTOCOL_ERROR,
            message=f"Tool {descriptor.qualified_name} advertises an invalid input schema: "
            f"{error.message}",
        )
    if not violations:
        return None
    details = []
    for violation in violations[:_MAX_VALIDATION_DETAILS]:
        # For a failed anyOf the top-level message says only that nothing
        # matched; the most relevant nested violation says what is wrong.
        specific = best_match([violation]) or violation
        details.append(
            {
                "field": ".".join(str(part) for part in specific.absolute_path) or "(root)",
                "message": specific.message,
            }
        )
    return StepError(
        code=INVALID_ARGUMENT,
        message=f"Arguments for {descriptor.qualified_name} do not match its input schema.",
        details=details,
    )


def classify_failure(failure: BaseException) -> StepError:
    """Translate an exception from the MCP client into a ``StepError``.

    The SDK reports transport problems inside exception groups, so the leaves
    are inspected. When several leaves are present the most specific wins:
    authentication, then timeout, then connectivity.
    """
    leaves = _leaves(failure)
    for leaf in leaves:
        if isinstance(leaf, httpx2.HTTPStatusError) and leaf.response.status_code in _AUTH_STATUSES:
            return StepError(
                code=SERVER_AUTH_FAILED,
                message="The MCP server rejected the copilot's credentials.",
                upstream_status=leaf.response.status_code,
            )
    for leaf in leaves:
        if isinstance(leaf, TimeoutError | httpx2.TimeoutException):
            return StepError(
                code=TIMEOUT, message="The MCP server did not answer in time.", retryable=True
            )
    for leaf in leaves:
        if isinstance(leaf, MCPError):
            if leaf.code == _UNAUTHENTICATED_RPC_CODE:
                return StepError(
                    code=SERVER_AUTH_FAILED,
                    message="The MCP server rejected the copilot's credentials.",
                )
            if leaf.message.startswith(_UNKNOWN_TOOL_PREFIX):
                return StepError(code=TOOL_NOT_FOUND, message=leaf.message)
            return StepError(code=PROTOCOL_ERROR, message=f"MCP error: {leaf.message}")
    for leaf in leaves:
        if isinstance(leaf, httpx2.HTTPStatusError):
            return StepError(
                code=SERVER_UNAVAILABLE,
                message=f"The MCP server answered with HTTP {leaf.response.status_code}.",
                retryable=True,
                upstream_status=leaf.response.status_code,
            )
        if isinstance(leaf, httpx2.TransportError | OSError):
            return StepError(
                code=SERVER_UNAVAILABLE,
                message="The MCP server could not be reached.",
                retryable=True,
            )
    for leaf in leaves:
        if isinstance(leaf, RuntimeError) and "structured content" in str(leaf).lower():
            return StepError(
                code=INVALID_OUTPUT,
                message="The tool returned a result that does not match its output schema.",
            )
    first = leaves[0] if leaves else failure
    return StepError(
        code=PROTOCOL_ERROR,
        message=f"Unexpected failure talking to the MCP server ({type(first).__name__}).",
    )


def _leaves(failure: BaseException) -> list[BaseException]:
    if isinstance(failure, BaseExceptionGroup):
        return [leaf for inner in failure.exceptions for leaf in _leaves(inner)]
    return [failure]


def _to_descriptor(server: str, tool: Tool) -> ToolDescriptor:
    annotations = tool.annotations
    read_only = bool(annotations.read_only_hint) if annotations is not None else False
    meta = tool.meta or {}
    return ToolDescriptor(
        server=server,
        name=tool.name,
        title=tool.title or (annotations.title if annotations and annotations.title else tool.name),
        description=tool.description or "",
        input_schema=tool.input_schema,
        output_schema=tool.output_schema,
        read_only=read_only,
        requires_approval=bool(meta.get("requires_approval", not read_only)),
    )


def _to_outcome(result: CallToolResult) -> ToolCallOutcome:
    meta = dict(result.meta or {})
    content = result.structured_content
    if not result.is_error:
        return ToolCallOutcome(ok=True, output=content, server_meta=meta)
    body = content.get("error") if isinstance(content, dict) else None
    if isinstance(body, dict):
        error = StepError(
            code=str(body.get("code", "UPSTREAM_ERROR")),
            message=str(body.get("message", "The tool reported an error.")),
            retryable=bool(body.get("retryable", False)),
            upstream_status=body.get("upstream_status"),
            details=body.get("details") if isinstance(body.get("details"), list) else None,
        )
    else:
        text = next((getattr(block, "text", "") for block in result.content), "")
        error = StepError(code="TOOL_ERROR", message=text or "The tool reported an error.")
    return ToolCallOutcome(ok=False, error=error, server_meta=meta)
