"""Process entry point shared by every MCP server.

A server's ``__main__`` builds its ``McpToolServer`` and calls ``run``. The
same server then runs over streamable HTTP inside the composed system, or over
stdio when it is launched on its own by an MCP host or the MCP inspector.
"""

import argparse
from collections.abc import Sequence

import anyio
import uvicorn
from mcp.server.stdio import stdio_server

from opskit.logging import configure_logging, get_logger
from opskit.mcpkit.http import ShutdownHook, create_http_app
from opskit.mcpkit.server import McpToolServer
from opskit.mcpkit.settings import McpServerSettings

logger = get_logger(__name__)


def parse_transport_override(argv: Sequence[str] | None, default: str) -> str:
    """Read an optional ``--transport`` flag that overrides the environment."""
    parser = argparse.ArgumentParser(description="Run the MCP server.")
    parser.add_argument(
        "--transport",
        choices=("http", "stdio"),
        default=default,
        help="streamable HTTP (default) or stdio",
    )
    return str(parser.parse_args(argv).transport)


async def serve_stdio(tool_server: McpToolServer, on_shutdown: ShutdownHook | None = None) -> None:
    """Serve one MCP connection on standard input and output until it closes."""
    try:
        async with stdio_server() as (read_stream, write_stream):
            await tool_server.server.run(
                read_stream,
                write_stream,
                tool_server.server.create_initialization_options(),
            )
    finally:
        if on_shutdown is not None:
            await on_shutdown()


def run(
    tool_server: McpToolServer,
    settings: McpServerSettings,
    argv: Sequence[str] | None = None,
    *,
    on_shutdown: ShutdownHook | None = None,
) -> None:
    """Configure logging and serve ``tool_server`` on the selected transport.

    Args:
        tool_server: The server to run.
        settings: Transport, address, token and log level.
        argv: Command line arguments; the process arguments by default.
        on_shutdown: Awaited once when serving ends, on the event loop that
            served, so that connections opened there can be closed there.
    """
    configure_logging(tool_server.name, settings.log_level)
    transport = parse_transport_override(argv, settings.transport)
    logger.info(
        "mcp_server_starting",
        mcp_server=tool_server.name,
        version=tool_server.version,
        transport=transport,
        tools=tool_server.tool_names,
    )
    if transport == "stdio":
        anyio.run(serve_stdio, tool_server, on_shutdown)
        return
    application = create_http_app(
        tool_server,
        auth_token=settings.auth_token.get_secret_value(),
        host=settings.host,
        on_shutdown=on_shutdown,
    )
    uvicorn.run(
        application,
        host=settings.host,
        port=settings.port,
        log_config=None,
        access_log=False,
    )
