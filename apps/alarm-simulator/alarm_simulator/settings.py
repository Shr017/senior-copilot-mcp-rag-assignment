"""Typed settings of the simulator, read once from the environment.

This is the only module that reads environment variables. Everything else
receives a ``Settings`` object.
"""

from datetime import datetime
from typing import Final

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from opskit.timeutil import parse_iso

DEFAULT_HOST: Final = "127.0.0.1"
DEFAULT_PORT: Final = 8000
DEFAULT_API_TOKEN: Final = "demo-token"  # noqa: S105 - documented demonstration token
DEFAULT_REFERENCE_TIME: Final = "2026-07-01T00:00:00Z"
DEFAULT_SEED: Final = 20260701
REFERENCE_TIME_NOW: Final = "now"


class Settings(BaseSettings):
    """Configuration of one simulator process.

    Environment variables carry the ``SIMULATOR_`` prefix, except
    ``LOG_LEVEL`` which is shared by every service.
    """

    model_config = SettingsConfigDict(
        env_prefix="SIMULATOR_", extra="ignore", populate_by_name=True
    )

    host: str = Field(default=DEFAULT_HOST, description="Bind address of the HTTP server.")
    port: int = Field(default=DEFAULT_PORT, ge=1, le=65535, description="Port of the HTTP server.")
    api_token: SecretStr = Field(
        default=SecretStr(DEFAULT_API_TOKEN),
        min_length=1,
        description="Bearer token that clients must present.",
    )
    reference_time: str = Field(
        default=DEFAULT_REFERENCE_TIME,
        description=(
            "The 'now' of the simulated plant: an ISO 8601 timestamp, or 'now' to "
            "anchor the dataset to the time the process starts."
        ),
    )
    seed: int = Field(default=DEFAULT_SEED, description="Seed of the dataset generator.")
    enable_faults: bool = Field(
        default=False, description="Expose the fault injection routes under /admin/faults."
    )
    log_level: str = Field(
        default="INFO",
        validation_alias=AliasChoices("LOG_LEVEL", "log_level"),
        description="Logging threshold.",
    )

    @field_validator("reference_time")
    @classmethod
    def _check_reference_time(cls, value: str) -> str:
        normalised = value.strip()
        if normalised.lower() == REFERENCE_TIME_NOW:
            return REFERENCE_TIME_NOW
        parse_iso(normalised)
        return normalised

    def resolve_reference_time(self, now: datetime) -> datetime:
        """Return the reference time as an instant.

        Args:
            now: The current time, used when the setting is ``now``.
        """
        if self.reference_time == REFERENCE_TIME_NOW:
            return now
        return parse_iso(self.reference_time)
