"""Streamable HTTP transport for an ``McpToolServer``.

The MCP endpoint is served at ``/mcp`` behind bearer authentication. A
``/health`` route is left open so that container orchestration can probe the
process without holding a credential.

The transport runs stateless with JSON responses: every protocol message is
one HTTP request answered by one HTTP response. A client that connects for a
single tool call therefore makes three requests: ``initialize``, the
``initialized`` notification and ``tools/call``. No session lives in server
memory, so a
restarted server needs no reconnection and any replica can answer a read.
Write tools are the exception to the second point: the record of spent
approval tokens is kept by the server that verified them, so replicas of a
server with write tools must share that record before they are scaled out.
"""

import hmac
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import asynccontextmanager
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import Lifespan

from opskit.logging import get_logger
from opskit.mcpkit.server import McpToolServer

logger = get_logger(__name__)

MCP_PATH = "/mcp"
HEALTH_PATH = "/health"
# JSON-RPC reserves -32000 to -32099 for errors defined by the server.
UNAUTHENTICATED_RPC_CODE = -32001
_BEARER_PREFIX = "Bearer "

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type AsgiApp = Callable[[Scope, Receive, Send], Awaitable[None]]
type ShutdownHook = Callable[[], Awaitable[None]]


class BearerAuthMiddleware:
    """Reject HTTP requests that do not present the expected bearer token.

    Written as plain ASGI so that it wraps the whole application, including
    routes added by the MCP SDK. The comparison is constant-time.
    """

    def __init__(self, app: AsgiApp, token: str, open_paths: frozenset[str]) -> None:
        if not token:
            raise ValueError("a bearer token is required to serve MCP over HTTP")
        self._app = app
        self._expected = (_BEARER_PREFIX + token).encode("utf-8")
        self._open_paths = open_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on only when it is authorised."""
        if scope["type"] != "http" or scope["path"] in self._open_paths:
            await self._app(scope, receive, send)
            return
        presented = dict(scope["headers"]).get(b"authorization", b"")
        if hmac.compare_digest(presented, self._expected):
            await self._app(scope, receive, send)
            return
        logger.warning("mcp_request_unauthenticated", path=scope["path"])
        # The body is a JSON-RPC error so that an MCP client reports the real
        # reason instead of a generic "server returned an error response".
        response = JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": UNAUTHENTICATED_RPC_CODE,
                    "message": "Unauthenticated: missing or invalid bearer token.",
                },
            },
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
        await response(scope, receive, send)


def create_http_app(
    tool_server: McpToolServer,
    *,
    auth_token: str,
    host: str,
    on_shutdown: ShutdownHook | None = None,
) -> AsgiApp:
    """Return the ASGI application that serves ``tool_server`` over HTTP.

    Args:
        tool_server: The server to expose.
        auth_token: The bearer token every MCP request must carry.
        host: The bind address. The SDK enables DNS-rebinding protection when
            this is a loopback address.
        on_shutdown: Awaited once when the application stops, after the last
            request. A server closes its connections and files here.
    """

    async def health(_request: Request) -> Response:
        return JSONResponse(
            {
                "status": "ok",
                "server": tool_server.name,
                "version": tool_server.version,
                "tools": len(tool_server.tool_names),
            }
        )

    application = tool_server.server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=True,
        host=host,
        custom_starlette_routes=[Route(HEALTH_PATH, health, methods=["GET"])],
    )
    if on_shutdown is not None:
        application.router.lifespan_context = _with_shutdown(
            application.router.lifespan_context, on_shutdown
        )
    return BearerAuthMiddleware(application, auth_token, frozenset({HEALTH_PATH}))


def _with_shutdown(serving: Lifespan[Starlette], on_shutdown: ShutdownHook) -> Lifespan[Starlette]:
    """Return a lifespan that runs ``on_shutdown`` after ``serving`` has ended."""

    @asynccontextmanager
    async def lifespan(application: Starlette) -> AsyncIterator[None]:
        try:
            async with serving(application):
                yield
        finally:
            await on_shutdown()

    return lifespan
