"""Settings common to every MCP server process.

Each server subclasses ``McpServerSettings`` and sets its own environment
prefix, for example ``ALARM_MCP_``, so that three servers can be configured
side by side from one environment file.
"""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_HOST = "127.0.0.1"


class McpServerSettings(BaseSettings):
    """Transport, authentication and logging settings of one MCP server."""

    model_config = SettingsConfigDict(extra="ignore")

    transport: Literal["http", "stdio"] = Field(
        default="http",
        description="How the server talks MCP: streamable HTTP or standard input/output.",
    )
    host: str = Field(default=DEFAULT_HOST, description="Bind address for the HTTP transport.")
    port: int = Field(default=9000, ge=1, le=65535, description="Port for the HTTP transport.")
    auth_token: SecretStr = Field(
        default=SecretStr(""),
        description="Bearer token that MCP clients must present over HTTP.",
    )
    log_level: str = Field(default="INFO", description="Logging threshold.")
