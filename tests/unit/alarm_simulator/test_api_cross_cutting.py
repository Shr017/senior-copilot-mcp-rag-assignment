"""Tests for what every route shares: authentication, trace metadata, errors, logging."""

import json
import logging
import re
from collections.abc import Callable, Iterator
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from alarm_simulator.app import create_app
from alarm_simulator.settings import Settings
from opskit.logging import JsonLogFormatter
from opskit.timeutil import parse_iso, utc_now

TRACE_HEADERS = {
    "trace_id": "trace-test-001",
    "x-client-id": "pytest-client",
    "x-metadata-tag": "unit-test",
}
PROTECTED_REQUESTS = [
    ("GET", "/assets/search?query=pump", None),
    ("GET", "/assets/AST-1001/metadata", None),
    ("GET", "/alarms", None),
    ("GET", "/alarms/ALM-000001", None),
    ("POST", "/alarms/summary", {}),
    ("POST", "/alarms/trends", {}),
    ("POST", "/alarms/correlation", {}),
    ("POST", "/alarms/flood-analysis", {}),
    ("POST", "/alarms/rationalization-candidates", {}),
    ("POST", "/alarms/priority-score", {}),
    ("POST", "/recommendations/operator-actions", {}),
    ("POST", "/calculation-code/generate", {}),
    ("POST", "/calculation-code/execute", {}),
    ("GET", "/analytics/kpi-definitions", None),
]


def test_health_needs_no_token(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "alarm-api-simulator"
    assert body["version"] == "1.0.0"
    assert body["reference_time"] == "2026-07-01T00:00:00Z"
    assert body["data_window"] == {
        "start_time": "2026-03-03T00:00:00Z",
        "end_time": "2026-07-01T00:00:00Z",
    }
    assert body["counts"]["assets"] == 24
    assert 2500 <= body["counts"]["alarms"] <= 4000


def test_the_dataset_can_be_anchored_to_the_current_time(
    make_settings: Callable[..., Settings],
) -> None:
    before = utc_now().replace(microsecond=0)

    body = TestClient(create_app(make_settings(reference_time="now"))).get("/health").json()

    reference_time = parse_iso(body["reference_time"])
    assert before <= reference_time <= utc_now()
    assert parse_iso(body["data_window"]["end_time"]) == reference_time
    assert parse_iso(body["data_window"]["start_time"]) == reference_time - timedelta(days=120)


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED_REQUESTS)
def test_every_other_route_rejects_a_missing_token(
    anonymous_client: TestClient, method: str, path: str, body: dict[str, object] | None
) -> None:
    response = anonymous_client.request(method, path, json=body)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"] == {
        "code": "UNAUTHORIZED",
        "message": "A valid bearer token is required.",
        "details": None,
    }


@pytest.mark.parametrize(
    "authorization",
    [
        "Bearer wrong-token",
        "Bearer ",
        "Basic dW5pdC10ZXN0LXRva2Vu",
        "unit-test-token",
        "Bearer t\u00f8ken",
    ],
)
def test_a_wrong_or_malformed_credential_is_rejected(
    anonymous_client: TestClient, authorization: str
) -> None:
    response = anonymous_client.get(
        "/alarms", headers={"Authorization": authorization.encode("utf-8")}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_the_correct_token_is_accepted(anonymous_client: TestClient, api_token: str) -> None:
    response = anonymous_client.get("/alarms", headers={"Authorization": f"Bearer {api_token}"})

    assert response.status_code == 200


def test_the_bearer_scheme_is_case_insensitive(
    anonymous_client: TestClient, api_token: str
) -> None:
    response = anonymous_client.get("/alarms", headers={"Authorization": f"bearer {api_token}"})

    assert response.status_code == 200


def test_trace_headers_are_echoed_in_headers_and_body(client: TestClient) -> None:
    response = client.get("/alarms", params={"page_size": 1}, headers=TRACE_HEADERS)

    assert response.status_code == 200
    for name, value in TRACE_HEADERS.items():
        assert response.headers[name] == value
    meta = response.json()["meta"]
    assert meta["trace_id"] == "trace-test-001"
    assert meta["client_id"] == "pytest-client"
    assert meta["metadata_tag"] == "unit-test"
    assert meta["request_id"] == response.headers["x-request-id"]
    assert re.fullmatch(r"req-[0-9a-f]{32}", meta["request_id"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", meta["generated_at"])


def test_a_trace_id_is_generated_when_the_caller_sends_none(client: TestClient) -> None:
    first = client.get("/health")
    second = client.get("/health", headers={"trace_id": "   "})

    for response in (first, second):
        trace_id = response.headers["trace_id"]
        assert re.fullmatch(r"trace-[0-9a-f]{32}", trace_id)
        assert response.json()["meta"]["trace_id"] == trace_id
        assert response.json()["meta"]["client_id"] is None
        assert response.json()["meta"]["metadata_tag"] is None
        assert "x-client-id" not in response.headers
        assert "x-metadata-tag" not in response.headers
    assert first.headers["trace_id"] != second.headers["trace_id"]
    assert first.headers["x-request-id"] != second.headers["x-request-id"]


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("GET", "/alarms", None, 401),
        ("GET", "/alarms/ALM-999999", None, 404),
        ("GET", "/no/such/route", None, 404),
        ("POST", "/alarms/summary", {"time_range": {}}, 422),
    ],
)
def test_trace_headers_are_echoed_on_errors(
    app: FastAPI,
    api_token: str,
    method: str,
    path: str,
    body: dict[str, object] | None,
    status: int,
) -> None:
    headers = dict(TRACE_HEADERS)
    if status != 401:
        headers["Authorization"] = f"Bearer {api_token}"

    response = TestClient(app).request(method, path, json=body, headers=headers)

    assert response.status_code == status
    for name, value in TRACE_HEADERS.items():
        assert response.headers[name] == value
    assert set(response.json()) == {"error", "meta"}
    assert set(response.json()["error"]) == {"code", "message", "details"}
    assert response.json()["meta"]["trace_id"] == "trace-test-001"
    assert response.json()["meta"]["client_id"] == "pytest-client"
    assert response.json()["meta"]["metadata_tag"] == "unit-test"


def test_the_api_description_declares_bearer_authentication(
    anonymous_client: TestClient,
) -> None:
    document = anonymous_client.get("/openapi.json").json()

    assert document["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    assert "security" not in document["paths"]["/health"]["get"]
    protected = [
        operation
        for path, operations in document["paths"].items()
        if path != "/health"
        for operation in operations.values()
    ]
    assert len(protected) == len(PROTECTED_REQUESTS)
    assert all(operation["security"] == [{"HTTPBearer": []}] for operation in protected)


def test_unknown_route_is_reported_in_the_uniform_shape(client: TestClient) -> None:
    response = client.get("/no/such/route")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_wrong_method_is_reported_in_the_uniform_shape(client: TestClient) -> None:
    response = client.delete("/alarms")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "BAD_REQUEST"
    assert "meta" in response.json()


def test_validation_errors_name_the_offending_fields(client: TestClient) -> None:
    response = client.post(
        "/alarms/summary",
        json={"time_range": {"start_time": "yesterday"}, "kpis": ["speed"], "extra": 1},
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["message"] == "The request failed validation."
    fields = {detail["field"] for detail in error["details"]}
    assert fields == {
        "body.time_range.start_time",
        "body.time_range.end_time",
        "body.kpis.0",
        "body.extra",
    }
    assert all(set(detail) == {"field", "message", "type"} for detail in error["details"])


def test_validation_errors_do_not_echo_the_rejected_input(client: TestClient) -> None:
    response = client.post("/alarms/priority-score", json={"alarm_id": 12345, "secret": "hunter2"})

    assert response.status_code == 422
    assert "hunter2" not in response.text


def test_malformed_json_is_a_bad_request(client: TestClient) -> None:
    response = client.post(
        "/alarms/summary", content=b'{"time_range": ', headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_REQUEST"
    assert response.json()["error"]["message"] == "The request body is not valid JSON."


@pytest.fixture
def failing_client(make_settings: Callable[..., Settings], api_token: str) -> TestClient:
    """A client for an application with one route that always raises."""
    app = create_app(make_settings())

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("database password is hunter2")

    return TestClient(app, headers={"Authorization": f"Bearer {api_token}"})


def test_unexpected_exceptions_become_a_generic_500(failing_client: TestClient) -> None:
    response = failing_client.get("/boom", headers=TRACE_HEADERS)

    assert response.status_code == 500
    assert response.json()["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "An unexpected error occurred.",
        "details": None,
    }
    assert "hunter2" not in response.text
    assert response.headers["trace_id"] == "trace-test-001"
    assert response.json()["meta"]["trace_id"] == "trace-test-001"


class _LineCollector(logging.Handler):
    """Formats records as they are emitted, while the trace context is bound."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonLogFormatter("test"))
        self.lines: list[dict[str, object]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(json.loads(self.format(record)))


@pytest.fixture
def log_lines() -> Iterator[list[dict[str, object]]]:
    logger = logging.getLogger("alarm_simulator.context")
    collector = _LineCollector()
    previous_level = logger.level
    logger.addHandler(collector)
    logger.setLevel(logging.INFO)
    yield collector.lines
    logger.removeHandler(collector)
    logger.setLevel(previous_level)


def test_each_request_writes_one_structured_log_line(
    client: TestClient, log_lines: list[dict[str, object]]
) -> None:
    client.get("/alarms/ALM-999999", params={"note": "x"}, headers=TRACE_HEADERS)

    requests = [line for line in log_lines if line["event"] == "http_request"]
    assert len(requests) == 1
    line = requests[0]
    assert line["method"] == "GET"
    assert line["path"] == "/alarms/ALM-999999"
    assert line["status"] == 404
    assert isinstance(line["duration_ms"], float)
    assert line["trace_id"] == "trace-test-001"
    assert line["client_id"] == "pytest-client"
    assert line["metadata_tag"] == "unit-test"
    assert str(line["request_id"]).startswith("req-")


def test_the_request_log_never_contains_the_token(
    client: TestClient, api_token: str, log_lines: list[dict[str, object]]
) -> None:
    client.get("/alarms")

    assert log_lines
    assert api_token not in json.dumps(log_lines)


def test_an_unhandled_error_is_logged_with_its_traceback(
    failing_client: TestClient, log_lines: list[dict[str, object]]
) -> None:
    failing_client.get("/boom")

    errors = [line for line in log_lines if line["event"] == "unhandled_error"]
    assert len(errors) == 1
    assert errors[0]["level"] == "ERROR"
    assert "RuntimeError" in str(errors[0]["exception"])
    assert [line["status"] for line in log_lines if line["event"] == "http_request"] == [500]


def test_two_applications_share_no_state(
    make_settings: Callable[..., Settings], api_token: str
) -> None:
    headers = {"Authorization": f"Bearer {api_token}"}
    first = TestClient(create_app(make_settings()), headers=headers)
    second = TestClient(create_app(make_settings()), headers=headers)
    filters = {"start_time": "2026-05-01T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}
    generated = first.post(
        "/calculation-code/generate",
        json={"calculation_type": "alarm_flood_index", "filters": filters},
    ).json()

    in_first = first.post(
        "/calculation-code/execute", json={"calculation_id": generated["calculation_id"]}
    )
    in_second = second.post(
        "/calculation-code/execute", json={"calculation_id": generated["calculation_id"]}
    )

    assert in_first.status_code == 200
    assert in_second.status_code == 404
