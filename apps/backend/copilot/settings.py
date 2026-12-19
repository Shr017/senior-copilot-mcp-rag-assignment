"""Configuration of the copilot backend.

Settings are read from the environment here and nowhere else. Everything else
receives a ``CopilotSettings`` object, which keeps configuration explicit and
makes every component constructible in a test. The one other reader of the
environment is the start-up code in ``copilot.api.app``, which hands it to the
loader of the MCP server list so that ``${NAME}`` placeholders in that file,
the server tokens, are filled in without the tokens being written to it.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

type LlmProviderName = Literal["offline", "openai", "azure"]

DEFAULT_SERVERS_CONFIG = Path(__file__).resolve().parent.parent / "config" / "mcp_servers.json"


class CopilotSettings(BaseSettings):
    """Settings read once at start-up from the environment."""

    model_config = SettingsConfigDict(extra="ignore")

    # --- HTTP interface -----------------------------------------------------
    copilot_host: str = Field(default="127.0.0.1", description="Bind address of the backend.")
    copilot_port: int = Field(default=8080, ge=1, le=65535, description="Port of the backend.")
    copilot_cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        description="Comma-separated origins allowed to call the backend from a browser.",
    )
    copilot_db_path: str = Field(
        default="data/copilot.sqlite3",
        description="SQLite file holding conversations, runs and approvals, or ':memory:'.",
    )
    log_level: str = Field(default="INFO", description="Logging threshold.")

    # --- language model -----------------------------------------------------
    llm_provider: LlmProviderName = Field(
        default="offline",
        description="'offline' uses the rule-based planner and the template synthesizer.",
    )
    llm_api_key: SecretStr = Field(default=SecretStr(""), description="Key for the provider.")
    llm_model: str = Field(default="", description="Model name, or Azure deployment name.")
    llm_base_url: str = Field(
        default="", description="Override for OpenAI-compatible endpoints. Optional."
    )
    azure_openai_endpoint: str = Field(default="", description="Azure OpenAI resource URL.")
    azure_openai_api_version: str = Field(
        default="2024-10-21", description="Azure OpenAI API version."
    )
    llm_timeout_seconds: float = Field(default=60.0, gt=0, description="Timeout per model call.")
    llm_temperature: float | None = Field(
        default=None,
        ge=0,
        le=2,
        description="Sampling temperature. Left unset by default because some models "
        "accept only their own default.",
    )
    llm_plan_corrections: int = Field(
        default=2, ge=0, le=5, description="Times an invalid plan is sent back for correction."
    )

    # --- MCP client ---------------------------------------------------------
    mcp_servers_config: Path = Field(
        default=DEFAULT_SERVERS_CONFIG, description="JSON file listing the MCP servers."
    )
    mcp_call_timeout_seconds: float = Field(
        default=45.0,
        gt=0,
        description=(
            "Upper bound for one tool call, including connecting. Keep it above the time "
            "an MCP server may spend on its own upstream retries."
        ),
    )
    mcp_discovery_timeout_seconds: float = Field(
        default=10.0, gt=0, description="Upper bound for discovering one server."
    )
    mcp_max_attempts: int = Field(
        default=2, ge=1, le=5, description="Tries per read-only tool call from the copilot."
    )
    mcp_retry_base_delay_seconds: float = Field(
        default=0.3, ge=0, description="Delay before the first retry of a tool call."
    )
    mcp_discovery_max_age_seconds: float = Field(
        default=60.0, ge=0, description="Age after which discovery is repeated before a run."
    )
    mcp_client_id: str = Field(
        default="operations-copilot", description="Client name sent in trace metadata."
    )

    # --- document retrieval -------------------------------------------------
    rag_ingest_on_startup: bool = Field(
        default=True,
        description="Ingest the document corpus when the backend starts. Unchanged "
        "documents are skipped. Further retrieval settings are read by the RAG package.",
    )

    # --- plan limits --------------------------------------------------------
    plan_max_steps: int = Field(default=16, ge=1, le=64, description="Steps allowed in a plan.")
    plan_max_fan_out: int = Field(
        default=8, ge=1, le=50, description="Elements a for_each step may process."
    )
    plan_max_parallel_steps: int = Field(
        default=4, ge=1, le=16, description="Steps executed at the same time."
    )

    # --- approvals ----------------------------------------------------------
    approval_signing_key: SecretStr = Field(
        default=SecretStr(""),
        description="Key shared with the MCP servers for signing write approvals.",
    )
    approval_ttl_seconds: int = Field(
        default=300, ge=30, le=3600, description="How long a pending approval stays valid."
    )

    def cors_origins(self) -> list[str]:
        """Return the allowed browser origins as a list."""
        return [origin.strip() for origin in self.copilot_cors_origins.split(",") if origin.strip()]
