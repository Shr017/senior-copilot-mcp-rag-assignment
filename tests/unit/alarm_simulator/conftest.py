"""Fixtures shared by the alarm simulator tests."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from alarm_simulator.app import create_app
from alarm_simulator.dataset import Dataset, build_dataset
from alarm_simulator.domain import Alarm, AlarmStatus, AlarmType, Severity
from alarm_simulator.settings import Settings

API_TOKEN = "unit-test-token"
DEFAULT_SEED = 20260701
REFERENCE_TIME = datetime(2026, 7, 1, tzinfo=UTC)
T0 = datetime(2026, 6, 1, tzinfo=UTC)


@pytest.fixture
def t0() -> datetime:
    """The instant that ``make_alarm`` offsets are measured from."""
    return T0


@pytest.fixture
def api_token() -> str:
    """The bearer token the test application accepts."""
    return API_TOKEN


@pytest.fixture
def make_alarm() -> Callable[..., Alarm]:
    """Build alarms for analytics tests from a few readable arguments.

    ``at`` is the start offset from ``t0`` in seconds. ``ack`` and ``clear``
    are delays in seconds after the start; ``None`` leaves the alarm
    unacknowledged or still standing.
    """
    counter = iter(range(1, 10_000))

    def factory(
        at: float = 0,
        *,
        name: str = "High Level",
        asset_id: str = "AST-1",
        asset_name: str = "Tank 1",
        tag: str = "TK-1",
        site: str = "SiteA",
        unit: str = "Unit 1",
        severity: Severity = Severity.MEDIUM,
        alarm_type: AlarmType = AlarmType.PROCESS,
        priority: int = 3,
        ack: float | None = None,
        clear: float | None = None,
        shelved: bool = False,
    ) -> Alarm:
        start = T0 + timedelta(seconds=at)
        return Alarm(
            alarm_id=f"ALM-{next(counter):06d}",
            asset_id=asset_id,
            asset_name=asset_name,
            tag=tag,
            site=site,
            unit=unit,
            alarm_name=name,
            alarm_type=alarm_type,
            severity=severity,
            priority=priority,
            status=_status_for(ack, clear, shelved),
            message=f"{tag} {name}",
            parameter="Level",
            value=91.0,
            setpoint=90.0,
            unit_of_measure="percent",
            start_time=start,
            acknowledged_time=None if ack is None else start + timedelta(seconds=ack),
            cleared_time=None if clear is None else start + timedelta(seconds=clear),
            operator_id=None if ack is None else "OP-T01",
            shelved=shelved,
        )

    return factory


def _status_for(ack: float | None, clear: float | None, shelved: bool) -> AlarmStatus:
    if shelved:
        return AlarmStatus.SHELVED
    if clear is not None:
        return AlarmStatus.CLEARED
    if ack is not None:
        return AlarmStatus.ACKNOWLEDGED
    return AlarmStatus.ACTIVE


@pytest.fixture(scope="session")
def dataset() -> Dataset:
    """The default dataset; generated once because it is immutable."""
    return build_dataset(seed=DEFAULT_SEED, reference_time=REFERENCE_TIME)


@pytest.fixture(scope="session")
def make_settings() -> Callable[..., Settings]:
    """Build settings that never depend on the developer's environment."""

    def factory(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "api_token": SecretStr(API_TOKEN),
            "reference_time": "2026-07-01T00:00:00Z",
            "seed": DEFAULT_SEED,
            "enable_faults": False,
            "log_level": "INFO",
        }
        values.update(overrides)
        return Settings(**values)

    return factory


@pytest.fixture(scope="session")
def app(make_settings: Callable[..., Settings]) -> FastAPI:
    """One application for the session; its dataset is immutable."""
    return create_app(make_settings())


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """A client that presents the valid bearer token."""
    return TestClient(app, headers={"Authorization": f"Bearer {API_TOKEN}"})


@pytest.fixture
def anonymous_client(app: FastAPI) -> TestClient:
    """A client that presents no credentials."""
    return TestClient(app)
