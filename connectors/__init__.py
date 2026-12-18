"""Connectors to source systems.

Each subpackage is the only code that knows how to talk to one system: the
Alarm Management API over HTTP, the maintenance database over SQL, and the
issue tracker. MCP servers depend on connectors; nothing else does.
"""
