"""Run the maintenance-workorders MCP server: ``python -m maintenance_mcp``."""

from maintenance_mcp.server import build_repository, build_server
from maintenance_mcp.settings import MaintenanceMcpSettings
from opskit.mcpkit.runner import run


def main() -> None:
    """Read settings from the environment and serve until stopped."""
    settings = MaintenanceMcpSettings()
    repository = build_repository(settings)
    server = build_server(repository, settings.approval_signing_key.get_secret_value())

    async def close_database() -> None:
        repository.close()

    run(server, settings, on_shutdown=close_database)


if __name__ == "__main__":
    main()
