"""Assembly of the issue-tracker MCP server."""

from pathlib import Path

from connectors.issues.base import IssueTracker
from connectors.issues.github import GitHubIssueTracker
from connectors.issues.local import LocalIssueTracker
from issues_mcp import SERVER_NAME, SERVER_VERSION
from issues_mcp.settings import IssuesMcpSettings
from issues_mcp.tools import IssueTools
from opskit.approval import ApprovalSigner, InMemoryNonceStore
from opskit.mcpkit import ApprovalGate, McpToolServer

INSTRUCTIONS = (
    "Draft, search and file issues. Drafting and searching are always allowed. Filing an "
    "issue changes data and needs a signed human approval."
)


def build_tracker(settings: IssuesMcpSettings) -> IssueTracker:
    """Choose the back end: GitHub when configured, otherwise the local store."""
    if settings.uses_github():
        return GitHubIssueTracker(
            repository=settings.github_repository,
            token=settings.github_token.get_secret_value(),
            api_url=settings.github_api_url,
        )
    return LocalIssueTracker(Path(settings.local_store_path))


def build_server(tracker: IssueTracker, approval_signing_key: str) -> McpToolServer:
    """Create the MCP server over ``tracker``.

    Raises:
        ValueError: If the approval signing key is missing or too short.
    """
    gate = ApprovalGate(ApprovalSigner(approval_signing_key), InMemoryNonceStore())
    return McpToolServer(
        SERVER_NAME, SERVER_VERSION, INSTRUCTIONS, IssueTools(tracker).specs(), gate
    )
