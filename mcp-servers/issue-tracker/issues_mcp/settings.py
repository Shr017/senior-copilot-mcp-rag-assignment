"""Configuration of the issue-tracker MCP server.

With ``GITHUB_TOKEN`` and ``GITHUB_REPOSITORY`` set, issues go to GitHub.
Without them the server uses a local file store, which keeps the workflow
usable offline.
"""

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from opskit.mcpkit.settings import McpServerSettings


class IssuesMcpSettings(McpServerSettings):
    """Settings read once at start-up from the environment."""

    model_config = SettingsConfigDict(env_prefix="ISSUES_MCP_", extra="ignore")

    port: int = Field(default=9002, ge=1, le=65535, description="Port for the HTTP transport.")
    github_token: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("GITHUB_TOKEN"),
        description="Token allowed to read and write issues. Empty selects the local store.",
    )
    github_repository: str = Field(
        default="",
        validation_alias=AliasChoices("GITHUB_REPOSITORY"),
        description="Repository as 'owner/name'. Empty selects the local store.",
    )
    github_api_url: str = Field(
        default="https://api.github.com",
        validation_alias=AliasChoices("GITHUB_API_URL"),
        description="Root of the GitHub REST API.",
    )
    local_store_path: str = Field(
        default="data/issues.json",
        validation_alias=AliasChoices("ISSUES_LOCAL_STORE_PATH"),
        description="File used by the local issue store.",
    )
    approval_signing_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("APPROVAL_SIGNING_KEY"),
        description="Key shared with the copilot approval service for write approvals.",
    )

    def uses_github(self) -> bool:
        """Return True when both GitHub settings are present."""
        return bool(self.github_token.get_secret_value() and self.github_repository)
