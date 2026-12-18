"""Configuration of the alarm-management MCP server.

Transport settings use the ``ALARM_MCP_`` prefix. The connection to the source
system uses the ``ALARM_API_`` names, which are shared with the simulator's
documentation and the sample environment file.
"""

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from opskit.mcpkit.settings import McpServerSettings


class AlarmMcpSettings(McpServerSettings):
    """Settings read once at start-up from the environment."""

    model_config = SettingsConfigDict(env_prefix="ALARM_MCP_", extra="ignore")

    alarm_api_base_url: str = Field(
        default="http://127.0.0.1:8000",
        validation_alias=AliasChoices("ALARM_API_BASE_URL"),
        description="Root URL of the Alarm Management API.",
    )
    alarm_api_token: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("ALARM_API_TOKEN"),
        description="Bearer token for the Alarm Management API.",
    )
    alarm_api_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        validation_alias=AliasChoices("ALARM_API_TIMEOUT_SECONDS"),
        description="Timeout of one request to the Alarm Management API.",
    )
    alarm_api_max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
        validation_alias=AliasChoices("ALARM_API_MAX_ATTEMPTS"),
        description="Total tries per request, including the first.",
    )
    alarm_api_retry_base_delay_seconds: float = Field(
        default=0.2,
        ge=0,
        validation_alias=AliasChoices("ALARM_API_RETRY_BASE_DELAY_SECONDS"),
        description="Delay before the first retry; doubles on each further retry.",
    )
    alarm_api_client_id: str = Field(
        default="alarm-management-mcp",
        validation_alias=AliasChoices("ALARM_API_CLIENT_ID"),
        description="Value sent in the x-client-id header.",
    )
