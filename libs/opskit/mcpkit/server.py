"""The MCP server that executes ``ToolSpec`` records.

``McpToolServer`` owns the two protocol handlers, ``tools/list`` and
``tools/call``. A call goes through the same stages for every tool:

1. Look up the tool. An unknown name is a protocol error.
2. Bind the trace context sent in the request metadata.
3. Validate the arguments against the input model.
4. For a write tool, verify the signed approval.
5. Run the handler.
6. Validate the handler's output against the output model.
7. Return the structured result with execution metadata.

A failure at stages 3 to 6 becomes an MCP result with ``isError`` set and a
machine-readable body, so the calling model or orchestrator can react to it.
"""

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.shared.exceptions import MCPError
from mcp_types.jsonrpc import INVALID_PARAMS
from pydantic import BaseModel, ValidationError

from opskit.approval import (
    APPROVAL_ARGUMENT,
    ApprovalError,
    ApprovalSigner,
    NonceStore,
)
from opskit.errors import ErrorCode, ToolError
from opskit.logging import get_logger
from opskit.mcpkit.toolspec import ToolCall, ToolSpec
from opskit.tracing import TraceContext, bind_trace, new_trace_id

logger = get_logger(__name__)

_TRACE_META_KEYS = ("request_id", "conversation_id", "client_id", "metadata_tag")
_MILLISECONDS = 1000.0


@dataclass(frozen=True, slots=True)
class ApprovalGate:
    """Everything needed to verify approvals for write tools."""

    signer: ApprovalSigner
    nonce_store: NonceStore


class McpToolServer:
    """An MCP server built from a list of tool specifications."""

    def __init__(
        self,
        name: str,
        version: str,
        instructions: str,
        tools: Sequence[ToolSpec[Any, Any]],
        approval_gate: ApprovalGate | None = None,
    ) -> None:
        """Create the server.

        Raises:
            ValueError: If two tools share a name, or a tool requires approval
                and no approval gate was supplied. Both are configuration
                mistakes that must stop the process at start-up.
        """
        self.name = name
        self.version = version
        self._tools: dict[str, ToolSpec[Any, Any]] = {}
        for spec in tools:
            if spec.name in self._tools:
                raise ValueError(f"duplicate tool name: {spec.name!r}")
            if spec.requires_approval and approval_gate is None:
                raise ValueError(f"tool {spec.name!r} requires approval but no gate is configured")
            self._tools[spec.name] = spec
        self._approval_gate = approval_gate
        self.server: Server[Any] = Server(
            name,
            version=version,
            instructions=instructions,
            on_list_tools=self._handle_list_tools,
            on_call_tool=self._handle_call_tool,
        )

    @property
    def tool_names(self) -> list[str]:
        """Names of the registered tools, in registration order."""
        return list(self._tools)

    async def _handle_list_tools(
        self,
        _context: ServerRequestContext[Any],
        _params: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[spec.to_mcp_tool() for spec in self._tools.values()])

    async def _handle_call_tool(
        self,
        context: ServerRequestContext[Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        spec = self._tools.get(params.name)
        if spec is None:
            raise MCPError(INVALID_PARAMS, f"Unknown tool: {params.name}")

        call = ToolCall(tool=spec.name, trace=_trace_from_meta(context.meta))
        started = time.perf_counter()
        with bind_trace(call.trace):
            try:
                payload = await self._execute(spec, params.arguments or {}, call)
            except ToolError as error:
                call.attempts = max(call.attempts, error.attempts)
                if error.upstream_status is not None:
                    call.upstream_status = error.upstream_status
                return self._finish(call, started, error=error)
            except Exception:
                logger.exception("tool_call_crashed", mcp_server=self.name, mcp_tool=spec.name)
                internal = ToolError(
                    ErrorCode.INTERNAL,
                    f"Tool {spec.name} failed with an internal error.",
                )
                return self._finish(call, started, error=internal)
            return self._finish(call, started, payload=payload)

    async def _execute(
        self,
        spec: ToolSpec[Any, Any],
        raw_arguments: Mapping[str, Any],
        call: ToolCall,
    ) -> dict[str, Any]:
        arguments = {key: value for key, value in raw_arguments.items() if key != APPROVAL_ARGUMENT}
        try:
            validated_input = spec.input_model.model_validate(arguments)
        except ValidationError as error:
            raise ToolError(
                ErrorCode.INVALID_ARGUMENT,
                f"Invalid arguments for tool {spec.name}.",
                details=_validation_details(error),
            ) from error

        if spec.requires_approval:
            self._verify_approval(spec, raw_arguments)

        result = await spec.handler(validated_input, call)
        return _validated_output(spec, result)

    def _verify_approval(self, spec: ToolSpec[Any, Any], raw_arguments: Mapping[str, Any]) -> None:
        gate = self._approval_gate
        if gate is None:  # Guarded in __init__; kept so the type checker can see it.
            raise ToolError(ErrorCode.INTERNAL, "Approval verification is not configured.")
        token = raw_arguments.get(APPROVAL_ARGUMENT)
        if not isinstance(token, str) or not token:
            raise ToolError(
                ErrorCode.APPROVAL_REQUIRED,
                f"Tool {spec.name} changes data and needs an explicit, signed human approval.",
            )
        try:
            gate.signer.verify(token, f"{self.name}.{spec.name}", raw_arguments, gate.nonce_store)
        except ApprovalError as error:
            raise ToolError(ErrorCode.APPROVAL_INVALID, f"Approval rejected: {error}.") from error

    def _finish(
        self,
        call: ToolCall,
        started: float,
        *,
        payload: dict[str, Any] | None = None,
        error: ToolError | None = None,
    ) -> types.CallToolResult:
        duration_ms = round((time.perf_counter() - started) * _MILLISECONDS, 2)
        outcome = "error" if error is not None else "ok"
        meta: dict[str, Any] = {
            "trace_id": call.trace.trace_id,
            "server": self.name,
            "tool": call.tool,
            "outcome": outcome,
            "duration_ms": duration_ms,
            "attempts": call.attempts,
            "upstream_status": call.upstream_status,
            **call.notes,
        }
        log_fields: dict[str, Any] = {
            "mcp_server": self.name,
            "mcp_tool": call.tool,
            "outcome": outcome,
            "duration_ms": duration_ms,
            "retry_count": call.attempts - 1,
            "api_status_code": call.upstream_status,
        }
        if error is not None:
            body: dict[str, Any] = {"error": error.to_payload()}
            logger.warning("tool_call_failed", error_code=error.code.value, **log_fields)
        else:
            body = payload if payload is not None else {}
            logger.info("tool_call_completed", **log_fields)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(body, separators=(",", ":")))],
            structured_content=body,
            is_error=error is not None,
            meta=meta,
        )


def _trace_from_meta(meta: Mapping[str, Any] | None) -> TraceContext:
    """Build the trace context from MCP request metadata.

    A caller that sends no trace identifier still gets one, so that every log
    line of the call can be correlated.
    """
    values = meta or {}
    trace_id = values.get("trace_id")
    optional = {
        key: str(values[key]) for key in _TRACE_META_KEYS if isinstance(values.get(key), str)
    }
    return TraceContext(
        trace_id=trace_id if isinstance(trace_id, str) and trace_id else new_trace_id(),
        **optional,
    )


def _validation_details(error: ValidationError) -> list[dict[str, Any]]:
    """Reduce a pydantic error to field, message and type.

    The rejected input value is deliberately left out: it is the caller's own
    data, it may be large, and it may be sensitive.
    """
    return [
        {
            "field": ".".join(str(part) for part in issue["loc"]) or "(root)",
            "message": issue["msg"],
            "type": issue["type"],
        }
        for issue in error.errors(include_url=False, include_input=False)
    ]


def _validated_output(spec: ToolSpec[Any, Any], result: object) -> dict[str, Any]:
    """Check a handler's return value against the tool's output model.

    A mismatch is a defect in the server, not in the caller's request, so it
    is reported as an internal error after being logged in full.
    """
    try:
        if not isinstance(result, BaseModel):
            raise TypeError(f"handler returned {type(result).__name__}, expected a model")
        validated = spec.output_model.model_validate(result.model_dump(mode="json"))
    except (ValidationError, TypeError) as error:
        logger.error("tool_output_invalid", mcp_tool=spec.name, reason=str(error))
        raise ToolError(
            ErrorCode.INTERNAL,
            f"Tool {spec.name} produced a result that does not match its output schema.",
        ) from error
    payload: dict[str, Any] = validated.model_dump(mode="json")
    return payload
