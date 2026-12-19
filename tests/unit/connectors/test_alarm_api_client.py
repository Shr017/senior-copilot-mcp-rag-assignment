"""Tests for the Alarm Management API client against a stub transport."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from connectors.alarm_api.client import AlarmApiClient
from connectors.alarm_api.errors import (
    AlarmApiAuthenticationError,
    AlarmApiConnectionError,
    AlarmApiError,
    AlarmApiNotFoundError,
    AlarmApiProtocolError,
    AlarmApiRateLimitError,
    AlarmApiServerError,
    AlarmApiTimeoutError,
    AlarmApiUnavailableError,
    AlarmApiValidationError,
)
from connectors.alarm_api.request_models import (
    AlarmListRequest,
    AlarmSummaryRequest,
    AssetSearchRequest,
    FloodAnalysisRequest,
    GenerateCalculationRequest,
    OperatorRecommendationsRequest,
    TimeRange,
)
from opskit.retry import RetryPolicy
from opskit.tracing import TraceContext

BASE_URL = "http://alarm-api.test"
TOKEN = "unit-test-token"
TRACE = TraceContext(trace_id="trace-unit-1", client_id="copilot", metadata_tag="unit")
META = {"trace_id": "trace-unit-1", "client_id": "copilot", "metadata_tag": "unit"}

type Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    """Stub transport handler that records requests and replays responses."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self._responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        outcome = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class NoSleep:
    """Collects backoff delays so no test waits."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


def ok(body: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={**body, "meta": META})


def api_error(status: int, code: str, message: str, details: Any = None) -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"code": code, "message": message, "details": details}, "meta": META}
    )


def make_client(
    handler: Handler, *, max_attempts: int = 3, sleep: NoSleep | None = None
) -> AlarmApiClient:
    return AlarmApiClient(
        base_url=BASE_URL + "/",
        token=TOKEN,
        client_id="alarm-mcp",
        retry_policy=RetryPolicy(
            max_attempts=max_attempts, base_delay_seconds=0.1, jitter_ratio=0.0
        ),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        sleep=sleep if sleep is not None else NoSleep(),
    )


def asset(asset_id: str = "AST-1001") -> dict[str, Any]:
    return {
        "asset_id": asset_id,
        "asset_name": "Boiler Feed Pump 101",
        "tag": "BFP-101",
        "asset_type": "pump",
        "site": "NorthPlant",
        "unit": "Unit 1",
        "area": "Feedwater",
        "criticality": "A",
        "match_score": 1.0,
    }


def alarm(number: int) -> dict[str, Any]:
    return {
        "alarm_id": f"ALM-{number:06d}",
        "asset_id": "AST-1001",
        "asset_name": "Boiler Feed Pump 101",
        "tag": "BFP-101",
        "site": "NorthPlant",
        "unit": "Unit 1",
        "alarm_name": "Low Suction Pressure",
        "alarm_type": "process",
        "severity": "high",
        "priority": 2,
        "status": "cleared",
        "message": "Suction pressure below 3.0 bar g",
        "parameter": "suction_pressure",
        "value": 2.8,
        "setpoint": 3.0,
        "unit_of_measure": "bar g",
        "start_time": "2026-06-01T10:00:00Z",
        "acknowledged_time": "2026-06-01T10:03:00Z",
        "cleared_time": "2026-06-01T10:20:00Z",
        "ack_delay_seconds": 180.0,
        "duration_seconds": 1200.0,
        "operator_id": "OP-7",
        "shelved": False,
    }


def alarm_page(numbers: list[int], *, page: int, total: int, has_next: bool) -> httpx.Response:
    return ok(
        {
            "data": [alarm(number) for number in numbers],
            "pagination": {
                "page": page,
                "page_size": len(numbers),
                "total_items": total,
                "total_pages": 3,
                "has_next": has_next,
                "has_previous": page > 1,
            },
        }
    )


SEARCH_BODY = {"query": "pump", "results": [asset()], "total": 1, "limit": 10}
TIME_RANGE = TimeRange(
    start_time=datetime(2026, 5, 1, tzinfo=UTC), end_time=datetime(2026, 7, 1, tzinfo=UTC)
)


@pytest.mark.anyio
async def test_request_carries_bearer_token_and_trace_headers() -> None:
    recorder = Recorder(ok(SEARCH_BODY))
    client = make_client(recorder)

    await client.search_assets(AssetSearchRequest(query="pump"), TRACE)

    sent = recorder.requests[0]
    assert sent.headers["authorization"] == f"Bearer {TOKEN}"
    assert sent.headers["trace_id"] == "trace-unit-1"
    assert sent.headers["x-client-id"] == "copilot"
    assert sent.headers["x-metadata-tag"] == "unit"


@pytest.mark.anyio
async def test_client_id_falls_back_to_the_configured_value() -> None:
    recorder = Recorder(ok(SEARCH_BODY))
    client = make_client(recorder)

    await client.search_assets(AssetSearchRequest(query="pump"), TraceContext(trace_id="t"))

    sent = recorder.requests[0]
    assert sent.headers["x-client-id"] == "alarm-mcp"
    assert "x-metadata-tag" not in sent.headers


@pytest.mark.anyio
async def test_search_builds_query_parameters_and_parses_the_response() -> None:
    recorder = Recorder(ok(SEARCH_BODY))
    client = make_client(recorder)

    response = await client.search_assets(
        AssetSearchRequest(query="Boiler Feed Pump 101", unit="Unit 1", limit=5), TRACE
    )

    sent = recorder.requests[0]
    assert sent.method == "GET"
    assert sent.url.path == "/assets/search"
    assert dict(sent.url.params) == {
        "query": "Boiler Feed Pump 101",
        "unit": "Unit 1",
        "limit": "5",
    }
    assert response.data.results[0].asset_id == "AST-1001"
    assert response.data.results[0].tag == "BFP-101"
    assert response.status_code == 200
    assert response.attempts == 1
    assert response.trace_id == "trace-unit-1"


@pytest.mark.anyio
async def test_alarm_filters_become_comma_lists_and_iso_timestamps() -> None:
    recorder = Recorder(alarm_page([1], page=1, total=1, has_next=False))
    client = make_client(recorder)

    await client.get_alarms(
        AlarmListRequest(
            asset_id="AST-1001",
            severity=["high", "critical"],
            status=["active"],
            start_time=datetime(2026, 4, 2, tzinfo=UTC),
            page_size=25,
        ),
        TRACE,
    )

    assert dict(recorder.requests[0].url.params) == {
        "asset_id": "AST-1001",
        "severity": "high,critical",
        "status": "active",
        "start_time": "2026-04-02T00:00:00Z",
        "page": "1",
        "page_size": "25",
        "sort_by": "start_time",
        "sort_order": "desc",
    }


@pytest.mark.anyio
async def test_post_body_omits_unset_fields() -> None:
    recorder = Recorder(
        ok(
            {
                "time_range": {
                    "start_time": "2026-05-01T00:00:00Z",
                    "end_time": "2026-07-01T00:00:00Z",
                },
                "group_by": ["alarm_name"],
                "kpis": ["alarm_count"],
                "totals": {"alarm_count": 22},
                "groups": [
                    {"key": {"alarm_name": "Low Suction Pressure"}, "kpis": {"alarm_count": 22}}
                ],
            }
        )
    )
    client = make_client(recorder)

    response = await client.summarize_alarms(
        AlarmSummaryRequest(
            asset_ids=["AST-1001"],
            time_range=TIME_RANGE,
            severity=["high", "critical"],
            group_by=["alarm_name"],
        ),
        TRACE,
    )

    sent = recorder.requests[0]
    assert sent.method == "POST"
    assert sent.url.path == "/alarms/summary"
    assert json.loads(sent.content) == {
        "asset_ids": ["AST-1001"],
        "time_range": {"start_time": "2026-05-01T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"},
        "severity": ["high", "critical"],
        "group_by": ["alarm_name"],
        "kpis": ["alarm_count"],
    }
    assert response.data.groups[0].kpis["alarm_count"] == 22


@pytest.mark.anyio
async def test_identifiers_are_encoded_as_a_single_path_segment() -> None:
    recorder = Recorder(api_error(404, "NOT_FOUND", "Asset not found"))
    client = make_client(recorder)

    with pytest.raises(AlarmApiNotFoundError):
        await client.get_asset_metadata("../admin/faults", TRACE)

    assert recorder.requests[0].url.raw_path == b"/assets/..%2Fadmin%2Ffaults/metadata"


@pytest.mark.anyio
@pytest.mark.parametrize("identifier", ["", " ", ".", ".."])
async def test_dot_segments_and_empty_identifiers_are_refused_before_any_request(
    identifier: str,
) -> None:
    recorder = Recorder(ok({}))
    client = make_client(recorder)

    with pytest.raises(AlarmApiValidationError, match="not a valid identifier"):
        await client.get_asset_metadata(identifier, TRACE)
    with pytest.raises(AlarmApiValidationError, match="not a valid identifier"):
        await client.get_alarm(identifier, TRACE)

    assert recorder.requests == []


@pytest.mark.anyio
async def test_pagination_ends_at_an_empty_page_even_if_another_is_announced() -> None:
    recorder = Recorder(
        alarm_page([1, 2], page=1, total=9, has_next=True),
        alarm_page([], page=2, total=9, has_next=True),
        alarm_page([], page=3, total=9, has_next=True),
    )
    client = make_client(recorder)

    response = await client.get_all_alarms(AlarmListRequest(page_size=2), TRACE, max_items=100)

    assert len(recorder.requests) == 2
    assert len(response.data.alarms) == 2
    assert response.data.truncated is True


@pytest.mark.anyio
async def test_pagination_is_followed_until_the_last_page() -> None:
    recorder = Recorder(
        alarm_page([1, 2], page=1, total=5, has_next=True),
        alarm_page([3, 4], page=2, total=5, has_next=True),
        alarm_page([5], page=3, total=5, has_next=False),
    )
    client = make_client(recorder)

    response = await client.get_all_alarms(AlarmListRequest(page_size=2), TRACE, max_items=100)

    assert [request.url.params["page"] for request in recorder.requests] == ["1", "2", "3"]
    assert [item.alarm_id for item in response.data.alarms] == [
        "ALM-000001",
        "ALM-000002",
        "ALM-000003",
        "ALM-000004",
        "ALM-000005",
    ]
    assert response.data.total_items == 5
    assert response.data.pages_fetched == 3
    assert response.data.truncated is False


@pytest.mark.anyio
async def test_pagination_stops_at_the_cap_and_reports_truncation() -> None:
    recorder = Recorder(
        alarm_page([1, 2], page=1, total=5, has_next=True),
        alarm_page([3, 4], page=2, total=5, has_next=True),
    )
    client = make_client(recorder)

    response = await client.get_all_alarms(AlarmListRequest(page_size=2), TRACE, max_items=3)

    assert len(recorder.requests) == 2
    assert len(response.data.alarms) == 3
    assert response.data.truncated is True


@pytest.mark.anyio
async def test_pagination_rejects_a_cap_below_one() -> None:
    client = make_client(Recorder(ok({})))

    with pytest.raises(ValueError, match="max_items"):
        await client.get_all_alarms(AlarmListRequest(), TRACE, max_items=0)


@pytest.mark.anyio
@pytest.mark.parametrize("status", [502, 503, 504])
async def test_unavailable_responses_are_retried_then_succeed(status: int) -> None:
    sleep = NoSleep()
    recorder = Recorder(
        api_error(status, "SERVICE_UNAVAILABLE", "down"),
        api_error(status, "SERVICE_UNAVAILABLE", "down"),
        ok(SEARCH_BODY),
    )
    client = make_client(recorder, sleep=sleep)

    response = await client.search_assets(AssetSearchRequest(query="pump"), TRACE)

    assert response.attempts == 3
    assert len(recorder.requests) == 3
    assert sleep.delays == [0.1, 0.2]


@pytest.mark.anyio
async def test_timeout_is_retried_and_raised_when_attempts_run_out() -> None:
    recorder = Recorder(httpx.ReadTimeout("slow"))
    client = make_client(recorder, max_attempts=3)

    with pytest.raises(AlarmApiTimeoutError) as raised:
        await client.search_assets(AssetSearchRequest(query="pump"), TRACE)

    assert raised.value.attempts == 3
    assert len(recorder.requests) == 3


@pytest.mark.anyio
async def test_connection_failure_is_retryable() -> None:
    recorder = Recorder(httpx.ConnectError("refused"), ok(SEARCH_BODY))
    client = make_client(recorder)

    response = await client.search_assets(AssetSearchRequest(query="pump"), TRACE)

    assert response.attempts == 2


@pytest.mark.anyio
async def test_connection_failure_is_raised_when_attempts_run_out() -> None:
    client = make_client(Recorder(httpx.ConnectError("refused")), max_attempts=2)

    with pytest.raises(AlarmApiConnectionError) as raised:
        await client.search_assets(AssetSearchRequest(query="pump"), TRACE)

    assert raised.value.attempts == 2
    assert raised.value.status_code is None


@pytest.mark.anyio
async def test_rate_limit_is_retryable() -> None:
    recorder = Recorder(api_error(429, "RATE_LIMITED", "slow down"))
    client = make_client(recorder, max_attempts=2)

    with pytest.raises(AlarmApiRateLimitError) as raised:
        await client.search_assets(AssetSearchRequest(query="pump"), TRACE)

    assert raised.value.attempts == 2
    assert raised.value.status_code == 429


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (400, AlarmApiValidationError),
        (401, AlarmApiAuthenticationError),
        (403, AlarmApiAuthenticationError),
        (404, AlarmApiNotFoundError),
        (422, AlarmApiValidationError),
        (500, AlarmApiServerError),
    ],
)
async def test_permanent_errors_are_mapped_and_not_retried(
    status: int, expected: type[AlarmApiError]
) -> None:
    recorder = Recorder(api_error(status, "X", "Alarm ALM-9 was not found"))
    client = make_client(recorder)

    with pytest.raises(expected) as raised:
        await client.get_alarm("ALM-9", TRACE)

    assert len(recorder.requests) == 1
    assert raised.value.status_code == status
    assert raised.value.attempts == 1


@pytest.mark.anyio
async def test_unavailable_error_type_after_retries() -> None:
    client = make_client(Recorder(api_error(503, "SERVICE_UNAVAILABLE", "down")), max_attempts=2)

    with pytest.raises(AlarmApiUnavailableError) as raised:
        await client.get_kpi_definitions(TRACE)

    assert raised.value.attempts == 2


@pytest.mark.anyio
async def test_validation_error_keeps_field_details() -> None:
    details = [{"field": "page_size", "message": "must be at most 500"}]
    client = make_client(Recorder(api_error(422, "VALIDATION_ERROR", "Invalid request", details)))

    with pytest.raises(AlarmApiValidationError) as raised:
        await client.get_alarms(AlarmListRequest(), TRACE)

    assert raised.value.message == "Invalid request"
    assert raised.value.details == details


@pytest.mark.anyio
async def test_authentication_error_never_echoes_the_token() -> None:
    client = make_client(Recorder(api_error(401, "UNAUTHORIZED", f"bad token {TOKEN}")))

    with pytest.raises(AlarmApiAuthenticationError) as raised:
        await client.get_system_status(TRACE)

    assert TOKEN not in raised.value.message


@pytest.mark.anyio
async def test_long_error_messages_are_truncated() -> None:
    client = make_client(Recorder(api_error(404, "NOT_FOUND", "x" * 5000)))

    with pytest.raises(AlarmApiNotFoundError) as raised:
        await client.get_alarm("ALM-1", TRACE)

    assert len(raised.value.message) == 300


@pytest.mark.anyio
async def test_non_json_error_body_still_maps_by_status() -> None:
    client = make_client(Recorder(httpx.Response(500, text="<html>oops</html>")))

    with pytest.raises(AlarmApiServerError) as raised:
        await client.get_alarm("ALM-1", TRACE)

    assert raised.value.message == "The Alarm API failed with status 500."


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=["a", "list"]),
        httpx.Response(
            200, json={"query": "pump", "results": "wrong type", "total": 1, "limit": 1}
        ),
    ],
)
async def test_response_that_breaks_the_contract_is_a_protocol_error(
    response: httpx.Response,
) -> None:
    client = make_client(Recorder(response))

    with pytest.raises(AlarmApiProtocolError):
        await client.search_assets(AssetSearchRequest(query="pump"), TRACE)


@pytest.mark.anyio
async def test_unknown_response_fields_are_ignored() -> None:
    body = {**SEARCH_BODY, "added_in_a_later_version": True}
    client = make_client(Recorder(ok(body)))

    response = await client.search_assets(AssetSearchRequest(query="pump"), TRACE)

    assert response.data.total == 1


@pytest.mark.anyio
async def test_every_operation_targets_its_documented_path() -> None:
    recorder = Recorder(httpx.Response(404, json={}))
    client = make_client(recorder)
    filters = {"start_time": TIME_RANGE.start_time, "end_time": TIME_RANGE.end_time}
    calls = [
        client.get_system_status(TRACE),
        client.get_asset_metadata("AST-1001", TRACE),
        client.get_alarm("ALM-000001", TRACE),
        client.score_priority("ALM-000001", TRACE),
        client.get_operator_recommendations(
            OperatorRecommendationsRequest(alarm_id="ALM-000001", include_related=True), TRACE
        ),
        client.analyze_flood(FloodAnalysisRequest(unit="Unit 2", time_range=TIME_RANGE), TRACE),
        client.generate_calculation(
            GenerateCalculationRequest.model_validate(
                {"calculation_type": "alarm_flood_index", "filters": filters}
            ),
            TRACE,
        ),
        client.get_kpi_definitions(TRACE),
    ]

    for call in calls:
        with pytest.raises(AlarmApiNotFoundError):
            await call

    assert [(request.method, request.url.path) for request in recorder.requests] == [
        ("GET", "/health"),
        ("GET", "/assets/AST-1001/metadata"),
        ("GET", "/alarms/ALM-000001"),
        ("POST", "/alarms/priority-score"),
        ("POST", "/recommendations/operator-actions"),
        ("POST", "/alarms/flood-analysis"),
        ("POST", "/calculation-code/generate"),
        ("GET", "/analytics/kpi-definitions"),
    ]


@pytest.mark.anyio
async def test_owned_http_client_is_closed() -> None:
    client = AlarmApiClient(base_url=BASE_URL, token=TOKEN, client_id="alarm-mcp")

    await client.aclose()

    assert client._http.is_closed


def test_time_range_must_run_forwards() -> None:
    with pytest.raises(ValidationError, match="start_time must be earlier"):
        TimeRange(start_time=TIME_RANGE.end_time, end_time=TIME_RANGE.start_time)


def test_flood_analysis_needs_a_unit_or_a_site() -> None:
    with pytest.raises(ValidationError, match="either unit or site is required"):
        FloodAnalysisRequest(time_range=TIME_RANGE)


def test_unknown_request_fields_are_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        AssetSearchRequest.model_validate({"query": "pump", "colour": "blue"})
