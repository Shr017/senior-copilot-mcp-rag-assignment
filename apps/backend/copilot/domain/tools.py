"""What the copilot knows about MCP servers and their tools after discovery."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

type ServerStatus = Literal["available", "unavailable"]


class ToolDescriptor(BaseModel):
    """One tool as advertised by an MCP server."""

    server: str
    name: str
    title: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    read_only: bool
    requires_approval: bool

    @property
    def qualified_name(self) -> str:
        """The name that is unique across servers: ``server.tool``."""
        return f"{self.server}.{self.name}"


class ServerDescriptor(BaseModel):
    """One MCP server, whether it could be reached, and what it offers."""

    name: str
    url: str
    status: ServerStatus
    error: str | None = Field(default=None, description="Why the server is unavailable.")
    protocol_version: str | None = None
    server_version: str | None = None
    instructions: str | None = None
    tools: list[ToolDescriptor] = Field(default_factory=list)
    checked_at: datetime
