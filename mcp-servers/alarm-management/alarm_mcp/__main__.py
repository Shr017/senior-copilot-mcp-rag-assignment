"""Run the alarm-management MCP server: ``python -m alarm_mcp``."""

from alarm_mcp.server import build_api_client, build_server
from alarm_mcp.settings import AlarmMcpSettings
from opskit.mcpkit.runner import run


def main() -> None:
    """Read settings from the environment and serve until stopped."""
    settings = AlarmMcpSettings()
    client = build_api_client(settings)
    run(build_server(client), settings, on_shutdown=client.aclose)


if __name__ == "__main__":
    main()
