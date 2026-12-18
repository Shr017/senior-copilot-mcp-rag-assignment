"""Run the alarm-management MCP server: ``python -m alarm_mcp``."""

from alarm_mcp.server import build_api_client, build_server
from alarm_mcp.settings import AlarmMcpSettings
from opskit.mcpkit.runner import run


def main() -> None:
    """Read settings from the environment and serve until stopped."""
    settings = AlarmMcpSettings()
    run(build_server(build_api_client(settings)), settings)


if __name__ == "__main__":
    main()
