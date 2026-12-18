"""Run the maintenance-workorders MCP server: ``python -m maintenance_mcp``."""

from maintenance_mcp.server import build_repository, build_server
from maintenance_mcp.settings import MaintenanceMcpSettings
from opskit.mcpkit.runner import run


def main() -> None:
    """Read settings from the environment and serve until stopped."""
    settings = MaintenanceMcpSettings()
    server = build_server(
        build_repository(settings), settings.approval_signing_key.get_secret_value()
    )
    run(server, settings)


if __name__ == "__main__":
    main()
