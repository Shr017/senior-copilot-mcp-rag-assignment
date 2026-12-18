"""Tests for the simulator settings."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from alarm_simulator.settings import Settings

NOW = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "SIMULATOR_HOST",
        "SIMULATOR_PORT",
        "SIMULATOR_API_TOKEN",
        "SIMULATOR_REFERENCE_TIME",
        "SIMULATOR_SEED",
        "SIMULATOR_ENABLE_FAULTS",
        "LOG_LEVEL",
    ):
        monkeypatch.delenv(name, raising=False)


def test_settings_have_documented_defaults() -> None:
    settings = Settings()

    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.api_token.get_secret_value() == "demo-token"
    assert settings.seed == 20260701
    assert settings.enable_faults is False
    assert settings.log_level == "INFO"
    assert settings.resolve_reference_time(NOW) == datetime(2026, 7, 1, tzinfo=UTC)


def test_settings_read_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIMULATOR_HOST", "10.20.30.40")
    monkeypatch.setenv("SIMULATOR_PORT", "8123")
    monkeypatch.setenv("SIMULATOR_API_TOKEN", "s3cret")
    monkeypatch.setenv("SIMULATOR_REFERENCE_TIME", "2026-01-15T06:00:00+02:00")
    monkeypatch.setenv("SIMULATOR_SEED", "7")
    monkeypatch.setenv("SIMULATOR_ENABLE_FAULTS", "true")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    settings = Settings()

    assert settings.host == "10.20.30.40"
    assert settings.port == 8123
    assert settings.api_token.get_secret_value() == "s3cret"
    assert settings.resolve_reference_time(NOW) == datetime(2026, 1, 15, 4, tzinfo=UTC)
    assert settings.seed == 7
    assert settings.enable_faults is True
    assert settings.log_level == "DEBUG"


def test_settings_anchor_the_reference_time_to_now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIMULATOR_REFERENCE_TIME", " NOW ")

    assert Settings().resolve_reference_time(NOW) == NOW


def test_settings_reject_an_unparseable_reference_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIMULATOR_REFERENCE_TIME", "next tuesday")

    with pytest.raises(ValidationError):
        Settings()


def test_settings_reject_an_empty_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIMULATOR_API_TOKEN", "")

    with pytest.raises(ValidationError):
        Settings()


def test_settings_do_not_reveal_the_token_when_printed() -> None:
    assert "demo-token" not in repr(Settings())
