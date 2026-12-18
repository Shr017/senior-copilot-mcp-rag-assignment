"""Shared building blocks used by every service in the copilot.

The package holds only cross-cutting code: time handling, structured logging,
trace context, secret redaction, the tool error taxonomy, retry policy, signed
write approvals, and the MCP server toolkit. It contains no business logic.
"""
