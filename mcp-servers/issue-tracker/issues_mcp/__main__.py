"""Run the issue-tracker MCP server: ``python -m issues_mcp``."""

from issues_mcp.server import build_server, build_tracker
from issues_mcp.settings import IssuesMcpSettings
from opskit.mcpkit.runner import run


def main() -> None:
    """Read settings from the environment and serve until stopped."""
    settings = IssuesMcpSettings()
    tracker = build_tracker(settings)
    server = build_server(tracker, settings.approval_signing_key.get_secret_value())
    run(server, settings, on_shutdown=tracker.aclose)


if __name__ == "__main__":
    main()
