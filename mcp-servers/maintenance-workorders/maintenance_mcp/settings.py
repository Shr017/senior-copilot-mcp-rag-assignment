"""Configuration of the maintenance-workorders MCP server."""

from datetime import datetime

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from opskit.mcpkit.settings import McpServerSettings
from opskit.timeutil import parse_iso, utc_now

DEFAULT_REFERENCE_TIME = "2026-07-01T00:00:00Z"
REFERENCE_NOW = "now"


class MaintenanceMcpSettings(McpServerSettings):
    """Settings read once at start-up from the environment."""

    model_config = SettingsConfigDict(env_prefix="MAINTENANCE_MCP_", extra="ignore")

    port: int = Field(default=9001, ge=1, le=65535, description="Port for the HTTP transport.")
    database_path: str = Field(
        default="data/maintenance.sqlite3",
        validation_alias=AliasChoices("MAINTENANCE_DB_PATH"),
        description="SQLite file of the maintenance system, or ':memory:'.",
    )
    reference_time: str = Field(
        default=DEFAULT_REFERENCE_TIME,
        validation_alias=AliasChoices("MAINTENANCE_REFERENCE_TIME"),
        description="The maintenance system's 'now': an ISO 8601 time, or 'now'.",
    )
    approval_signing_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("APPROVAL_SIGNING_KEY"),
        description="Key shared with the copilot approval service for write approvals.",
    )

    def follows_wall_clock(self) -> bool:
        """Return whether the maintenance system's time is the real time."""
        return self.reference_time.strip().lower() == REFERENCE_NOW

    def resolved_reference_time(self) -> datetime:
        """Return the reference time at this moment as a datetime."""
        if self.follows_wall_clock():
            return utc_now()
        return parse_iso(self.reference_time)
