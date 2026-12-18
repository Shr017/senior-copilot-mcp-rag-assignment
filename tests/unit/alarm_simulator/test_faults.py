"""Tests for fault injection: the registry and its effect on requests."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from alarm_simulator.app import create_app
from alarm_simulator.faults import FaultLimitError, FaultMode, FaultRegistry
from alarm_simulator.settings import Settings


class RecordingSleep:
    """Stands in for ``asyncio.sleep`` and records what was asked of it."""

    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


@pytest.fixture
def sleep() -> RecordingSleep:
    return RecordingSleep()


@pytest.fixture
def fault_client(
    make_settings: Callable[..., Settings], api_token: str, sleep: RecordingSleep
) -> TestClient:
    app = create_app(make_settings(enable_faults=True), sleep=sleep)
    return TestClient(app, headers={"Authorization": f"Bearer {api_token}"})


def test_registry_matches_by_path_prefix() -> None:
    registry = FaultRegistry()
    fault = registry.add("/alarms", FaultMode.ERROR, 503, 0, None)

    assert registry.take("/alarms/summary") == fault
    assert registry.take("/assets/search") is None
    assert registry.list() == (fault,)


def test_registry_uses_up_a_limited_fault() -> None:
    registry = FaultRegistry()
    registry.add("/alarms", FaultMode.ERROR, 503, 0, remaining=2)

    first = registry.take("/alarms")
    listed_after_first = registry.list()
    second = registry.take("/alarms")

    assert first is not None
    assert second is not None
    assert [fault.remaining for fault in listed_after_first] == [1]
    assert registry.take("/alarms") is None
    assert registry.list() == ()


def test_registry_applies_the_oldest_matching_fault() -> None:
    registry = FaultRegistry()
    older = registry.add("/alarms", FaultMode.ERROR, 500, 0, None)
    registry.add("/alarms/summary", FaultMode.ERROR, 503, 0, None)

    assert registry.take("/alarms/summary") == older


def test_registry_clear_removes_everything() -> None:
    registry = FaultRegistry()
    registry.add("/a", FaultMode.ERROR, 503, 0, None)
    registry.add("/b", FaultMode.DELAY, 503, 10, None)

    assert registry.clear() == 2
    assert registry.list() == ()
    assert registry.clear() == 0


def test_registry_is_bounded() -> None:
    registry = FaultRegistry(max_faults=1)
    registry.add("/a", FaultMode.ERROR, 503, 0, None)

    with pytest.raises(FaultLimitError):
        registry.add("/b", FaultMode.ERROR, 503, 0, None)


def test_admin_routes_do_not_exist_when_faults_are_disabled(client: TestClient) -> None:
    body = {"path_prefix": "/alarms", "mode": "error"}

    assert client.post("/admin/faults", json=body).status_code == 404
    assert client.get("/admin/faults").status_code == 404
    assert client.delete("/admin/faults").status_code == 404


def test_admin_routes_require_the_token(fault_client: TestClient) -> None:
    response = fault_client.get("/admin/faults", headers={"Authorization": "Bearer wrong"})

    assert response.status_code == 401


def test_error_fault_fails_matching_requests_in_the_uniform_shape(
    fault_client: TestClient,
) -> None:
    created = fault_client.post("/admin/faults", json={"path_prefix": "/alarms", "mode": "error"})

    failed = fault_client.get("/alarms", headers={"trace_id": "trace-fault-1"})
    untouched = fault_client.get("/assets/search", params={"query": "pump"})

    assert created.status_code == 200
    assert created.json()["fault_id"].startswith("fault-")
    assert created.json()["status_code"] == 503
    assert created.json()["remaining"] is None
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert created.json()["fault_id"] in failed.json()["error"]["message"]
    assert failed.json()["meta"]["trace_id"] == "trace-fault-1"
    assert failed.headers["trace_id"] == "trace-fault-1"
    assert untouched.status_code == 200


@pytest.mark.parametrize(
    ("status_code", "code"),
    [
        (500, "INTERNAL_ERROR"),
        (502, "SERVICE_UNAVAILABLE"),
        (429, "BAD_REQUEST"),
        (404, "NOT_FOUND"),
    ],
)
def test_error_fault_returns_the_configured_status(
    fault_client: TestClient, status_code: int, code: str
) -> None:
    fault_client.post(
        "/admin/faults",
        json={"path_prefix": "/alarms", "mode": "error", "status_code": status_code},
    )

    response = fault_client.get("/alarms")

    assert response.status_code == status_code
    assert response.json()["error"]["code"] == code


def test_fault_with_a_remaining_count_expires(fault_client: TestClient) -> None:
    fault_client.post(
        "/admin/faults", json={"path_prefix": "/alarms", "mode": "error", "remaining": 2}
    )

    statuses = [fault_client.get("/alarms").status_code for _ in range(3)]
    faults_left = fault_client.get("/admin/faults").json()["faults"]

    assert statuses == [503, 503, 200]
    assert faults_left == []


def test_listing_shows_the_remaining_count_going_down(fault_client: TestClient) -> None:
    fault_client.post(
        "/admin/faults", json={"path_prefix": "/alarms", "mode": "error", "remaining": 3}
    )
    fault_client.get("/alarms")

    listed = fault_client.get("/admin/faults").json()

    assert [fault["remaining"] for fault in listed["faults"]] == [2]
    assert listed["faults"][0]["path_prefix"] == "/alarms"
    assert "meta" in listed


def test_delay_fault_waits_and_then_serves_the_request(
    fault_client: TestClient, sleep: RecordingSleep
) -> None:
    fault_client.post(
        "/admin/faults", json={"path_prefix": "/alarms", "mode": "delay", "delay_ms": 1500}
    )

    response = fault_client.get("/alarms", params={"page_size": 1})

    assert response.status_code == 200
    assert len(response.json()["data"]) == 1
    assert sleep.calls == [1.5]


def test_timeout_fault_holds_the_request_and_answers_504(
    fault_client: TestClient, sleep: RecordingSleep
) -> None:
    fault_client.post(
        "/admin/faults", json={"path_prefix": "/alarms", "mode": "timeout", "delay_ms": 4000}
    )

    response = fault_client.get("/alarms")

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert sleep.calls == [4.0]


def test_timeout_fault_has_a_default_hold_time(
    fault_client: TestClient, sleep: RecordingSleep
) -> None:
    fault_client.post("/admin/faults", json={"path_prefix": "/alarms", "mode": "timeout"})

    fault_client.get("/alarms")

    assert sleep.calls == [30.0]


def test_deleting_faults_restores_normal_service(fault_client: TestClient) -> None:
    fault_client.post("/admin/faults", json={"path_prefix": "/", "mode": "error"})
    broken = fault_client.get("/health")

    deleted = fault_client.delete("/admin/faults")

    assert broken.status_code == 503
    assert deleted.status_code == 200
    assert deleted.json()["removed"] == 1
    assert fault_client.get("/health").status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"path_prefix": "alarms", "mode": "error"},
        {"path_prefix": "/alarms", "mode": "explode"},
        {"path_prefix": "/alarms", "mode": "error", "status_code": 200},
        {"path_prefix": "/alarms", "mode": "delay", "delay_ms": -1},
        {"path_prefix": "/alarms", "mode": "delay", "delay_ms": 600_000},
        {"path_prefix": "/alarms", "mode": "error", "remaining": 0},
        {"path_prefix": "/alarms", "mode": "error", "unknown": True},
        {"mode": "error"},
    ],
)
def test_invalid_fault_requests_are_rejected(
    fault_client: TestClient, body: dict[str, object]
) -> None:
    response = fault_client.post("/admin/faults", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fault_client.get("/admin/faults").json()["faults"] == []


def test_the_number_of_faults_is_limited(fault_client: TestClient) -> None:
    body = {"path_prefix": "/alarms", "mode": "error"}
    accepted = [fault_client.post("/admin/faults", json=body).status_code for _ in range(50)]

    refused = fault_client.post("/admin/faults", json=body)

    assert accepted == [200] * 50
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "BAD_REQUEST"
    assert len(fault_client.get("/admin/faults").json()["faults"]) == 50
