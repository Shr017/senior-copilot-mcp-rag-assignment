"""A small toolkit for building MCP servers with uniform behaviour.

Every server in this repository declares its tools as ``ToolSpec`` records and
hands them to ``McpToolServer``. Validation, error mapping, trace propagation,
approval checks and logging are then identical across servers, because they
are implemented once, here.
"""

from opskit.mcpkit.server import ApprovalGate, McpToolServer
from opskit.mcpkit.toolspec import ToolCall, ToolSpec

__all__ = ["ApprovalGate", "McpToolServer", "ToolCall", "ToolSpec"]
