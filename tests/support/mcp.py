"""Helpers for tests that need MCP servers without starting processes."""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.server import Server

from copilot.registry.config import McpServerConfig
from copilot.registry.registry import ClientFactory


def config_for(name: str) -> McpServerConfig:
    """Return a server configuration whose URL is never dialled in-process."""
    return McpServerConfig(name=name, url=f"http://{name}.test/mcp", token="test-token")


def in_process_factory(servers: Mapping[str, Server]) -> ClientFactory:
    """Return a client factory that connects to servers living in this process.

    A server that is not in ``servers`` behaves like one that is down: the
    connection attempt fails with a transport error.
    """

    @asynccontextmanager
    async def connect(config: McpServerConfig) -> AsyncIterator[Client]:
        server = servers.get(config.name)
        if server is None:
            raise httpx2.ConnectError(f"connection refused: {config.url}")
        async with Client(server) as client:
            yield client

    return connect
