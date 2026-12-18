"""Tests for the asset routes and the alarm list and detail routes."""

from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

ALARM_FIELDS = {
    "alarm_id",
    "asset_id",
    "asset_name",
    "tag",
    "site",
    "unit",
    "alarm_name",
    "alarm_type",
    "severity",
    "priority",
    "status",
    "message",
    "parameter",
    "value",
    "setpoint",
    "unit_of_measure",
    "start_time",
    "acknowledged_time",
    "cleared_time",
    "ack_delay_seconds",
    "duration_seconds",
    "operator_id",
    "shelved",
}
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def all_alarms(client: TestClient, **params: Any) -> list[dict[str, Any]]:
    """Read every page of an alarm query."""
    alarms: list[dict[str, Any]] = []
    page = 1
    while True:
        response = client.get("/alarms", params={**params, "page": page, "page_size": 500})
        assert response.status_code == 200, response.text
        body = response.json()
        alarms += body["data"]
        if not body["pagination"]["has_next"]:
            return alarms
        page += 1


def test_search_returns_the_contract_shape(client: TestClient) -> None:
    response = client.get("/assets/search", params={"query": "Boiler Feed Pump 101"})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"query", "results", "total", "limit", "meta"}
    assert body["query"] == "Boiler Feed Pump 101"
    assert body["limit"] == 10
    assert body["total"] == 1
    assert body["results"] == [
        {
            "asset_id": "AST-1001",
            "asset_name": "Boiler Feed Pump 101",
            "tag": "BFP-101",
            "asset_type": "pump",
            "site": "NorthPlant",
            "unit": "Unit 1",
            "area": "Boiler Feedwater",
            "criticality": "A",
            "match_score": 1.0,
        }
    ]


def test_search_applies_filters_and_limit(client: TestClient) -> None:
    motors = client.get("/assets/search", params={"query": "motor", "unit": "Unit 5", "limit": 2})
    pumps = client.get(
        "/assets/search", params={"query": "pump", "site": "SouthPlant", "asset_type": "pump"}
    )

    assert [result["asset_id"] for result in motors.json()["results"]] == ["AST-5001", "AST-5002"]
    assert motors.json()["total"] == 3
    assert motors.json()["limit"] == 2
    assert [result["tag"] for result in pumps.json()["results"]] == ["PP-420"]


def test_search_with_no_match_is_an_empty_success(client: TestClient) -> None:
    response = client.get("/assets/search", params={"query": "submarine"})

    assert response.status_code == 200
    assert response.json()["results"] == []
    assert response.json()["total"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"query": ""},
        {"query": "   "},
        {"query": "pump", "limit": 0},
        {"query": "pump", "limit": 101},
        {"query": "pump", "limit": "many"},
        {"query": "x" * 101},
    ],
)
def test_search_rejects_invalid_parameters(client: TestClient, params: dict[str, Any]) -> None:
    response = client.get("/assets/search", params=params)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_metadata_returns_the_contract_shape(client: TestClient) -> None:
    response = client.get("/assets/AST-1001/metadata")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "asset_id",
        "asset_name",
        "tag",
        "asset_type",
        "site",
        "unit",
        "area",
        "criticality",
        "manufacturer",
        "model",
        "installed_on",
        "parent_system",
        "description",
        "design_limits",
        "alarm_setpoints",
        "related_assets",
        "maintenance_strategy",
        "meta",
    }
    assert body["installed_on"] == "2014-03-18"
    assert body["design_limits"][0] == {
        "parameter": "Suction pressure, normal operating range",
        "unit": "bar g",
        "low": 4.5,
        "high": 6.0,
    }
    assert body["alarm_setpoints"][0] == {
        "alarm_name": "Low Suction Pressure",
        "parameter": "Suction pressure",
        "setpoint": 3.0,
        "unit": "bar g",
        "severity": "high",
        "direction": "low",
    }
    assert body["related_assets"][0] == {
        "asset_id": "AST-1002",
        "asset_name": "Boiler Feed Pump 102",
        "relationship": "standby",
    }


def test_metadata_of_an_unknown_asset_is_not_found(client: TestClient) -> None:
    response = client.get("/assets/AST-9999/metadata")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert "AST-9999" in response.json()["error"]["message"]


def test_alarm_list_returns_the_contract_shape(client: TestClient) -> None:
    response = client.get("/alarms")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"data", "pagination", "meta"}
    assert len(body["data"]) == 50
    assert all(set(alarm) == ALARM_FIELDS for alarm in body["data"])
    assert set(body["pagination"]) == {
        "page",
        "page_size",
        "total_items",
        "total_pages",
        "has_next",
        "has_previous",
    }
    assert body["pagination"]["page"] == 1
    assert body["pagination"]["page_size"] == 50
    assert body["pagination"]["has_previous"] is False


def test_alarm_list_defaults_to_newest_first(client: TestClient) -> None:
    starts = [alarm["start_time"] for alarm in client.get("/alarms").json()["data"]]

    assert starts == sorted(starts, reverse=True)
    assert all(start.endswith("Z") for start in starts)


def test_alarm_list_pages_cover_the_result_exactly_once(client: TestClient) -> None:
    first = client.get("/alarms", params={"asset_id": "AST-1001", "page_size": 25}).json()
    pages = [
        client.get("/alarms", params={"asset_id": "AST-1001", "page_size": 25, "page": page})
        for page in range(1, first["pagination"]["total_pages"] + 1)
    ]

    identifiers = [alarm["alarm_id"] for page in pages for alarm in page.json()["data"]]
    total = first["pagination"]["total_items"]
    assert first["pagination"]["total_pages"] == -(-total // 25)
    assert len(identifiers) == total
    assert len(set(identifiers)) == total
    assert pages[-1].json()["pagination"]["has_next"] is False
    assert pages[-1].json()["pagination"]["has_previous"] is True


def test_alarm_list_page_beyond_the_end_is_empty(client: TestClient) -> None:
    body = client.get("/alarms", params={"asset_id": "AST-1001", "page": 999}).json()

    assert body["data"] == []
    assert body["pagination"]["has_next"] is False
    assert body["pagination"]["has_previous"] is True


@pytest.mark.parametrize(
    "params",
    [
        {"page": 0},
        {"page": -1},
        {"page": "two"},
        {"page_size": 0},
        {"page_size": 501},
        {"sort_by": "colour"},
        {"sort_order": "sideways"},
        {"severity": "urgent"},
        {"status": "active,gone"},
        {"alarm_type": "weather"},
        {"start_time": "not-a-time"},
        {"start_time": "2026-07-01T00:00:00Z", "end_time": "2026-05-01T00:00:00Z"},
        {"start_time": "2026-07-01T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"},
    ],
)
def test_alarm_list_rejects_invalid_parameters(client: TestClient, params: dict[str, Any]) -> None:
    response = client.get("/alarms", params=params)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"][0]["field"].startswith("query.")


def test_alarm_list_accepts_the_maximum_page_size(client: TestClient) -> None:
    body = client.get("/alarms", params={"page_size": 500}).json()

    assert len(body["data"]) == 500


@pytest.mark.parametrize(
    ("params", "field", "allowed"),
    [
        ({"asset_id": "AST-3001"}, "asset_id", {"AST-3001"}),
        ({"site": "EastRefinery"}, "site", {"EastRefinery"}),
        ({"unit": "Unit 4"}, "unit", {"Unit 4"}),
        ({"severity": "critical"}, "severity", {"critical"}),
        ({"severity": "high,critical"}, "severity", {"high", "critical"}),
        ({"severity": " High , CRITICAL "}, "severity", {"high", "critical"}),
        ({"status": "active"}, "status", {"active"}),
        (
            {"status": "active,acknowledged,shelved"},
            "status",
            {"active", "acknowledged", "shelved"},
        ),
        ({"alarm_type": "safety"}, "alarm_type", {"safety"}),
        ({"alarm_type": "safety,system"}, "alarm_type", {"safety", "system"}),
    ],
)
def test_alarm_list_filters(
    client: TestClient, params: dict[str, str], field: str, allowed: set[str]
) -> None:
    alarms = all_alarms(client, **params)

    assert alarms
    assert {alarm[field] for alarm in alarms} == allowed


def test_alarm_list_combines_filters(client: TestClient) -> None:
    alarms = all_alarms(client, site="EastRefinery", status="active", alarm_type="device")

    assert alarms
    assert all(
        (alarm["site"], alarm["status"], alarm["alarm_type"])
        == ("EastRefinery", "active", "device")
        for alarm in alarms
    )


def test_alarm_list_time_range_is_half_open(client: TestClient) -> None:
    alarms = all_alarms(
        client, start_time="2026-06-11T03:12:00Z", end_time="2026-06-11T03:12:30Z", unit="Unit 2"
    )
    boundary = alarms[0]["start_time"]

    excluded = all_alarms(client, start_time="2026-06-11T03:00:00Z", end_time=boundary)
    included = all_alarms(client, start_time=boundary, end_time="2026-06-11T03:12:30Z")

    assert alarms
    assert all("2026-06-11T03:12:00Z" <= a["start_time"] < "2026-06-11T03:12:30Z" for a in alarms)
    assert boundary not in {alarm["start_time"] for alarm in excluded}
    assert boundary in {alarm["start_time"] for alarm in included}


def test_alarm_list_reads_times_without_an_offset_as_utc(client: TestClient) -> None:
    with_offset = all_alarms(
        client, start_time="2026-06-11T03:00:00Z", end_time="2026-06-11T04:00:00Z"
    )
    without_offset = all_alarms(
        client, start_time="2026-06-11T03:00:00", end_time="2026-06-11T04:00:00"
    )
    other_zone = all_alarms(
        client, start_time="2026-06-11T05:00:00+02:00", end_time="2026-06-11T06:00:00+02:00"
    )

    assert with_offset
    assert without_offset == with_offset
    assert other_zone == with_offset


@pytest.mark.parametrize("order", ["asc", "desc"])
@pytest.mark.parametrize(
    "sort_by", ["start_time", "severity", "priority", "ack_delay_seconds", "duration_seconds"]
)
def test_alarm_list_sorts_by_every_field(client: TestClient, sort_by: str, order: str) -> None:
    alarms = all_alarms(client, unit="Unit 5", sort_by=sort_by, sort_order=order)

    def key(alarm: dict[str, Any]) -> float:
        value = alarm[sort_by]
        if sort_by == "severity":
            return SEVERITY_RANK[value]
        if sort_by == "start_time":
            return datetime.fromisoformat(value).timestamp()
        return float(value)

    present = [key(alarm) for alarm in alarms if alarm[sort_by] is not None]
    missing_positions = [index for index, alarm in enumerate(alarms) if alarm[sort_by] is None]
    assert present == sorted(present, reverse=order == "desc")
    assert missing_positions == list(range(len(present), len(alarms)))
    if sort_by in {"ack_delay_seconds", "duration_seconds"}:
        assert missing_positions


def test_alarm_detail_adds_the_recurrence_history(client: TestClient) -> None:
    latest = client.get(
        "/alarms", params={"asset_id": "AST-1001", "severity": "high", "page_size": 1}
    ).json()["data"][0]

    response = client.get(f"/alarms/{latest['alarm_id']}")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == ALARM_FIELDS | {"recurrence_count_30d", "previous_occurrence_id", "meta"}
    assert {field: body[field] for field in ALARM_FIELDS} == latest
    assert body["alarm_name"] == "Low Suction Pressure"
    assert body["recurrence_count_30d"] == 11
    previous = client.get(f"/alarms/{body['previous_occurrence_id']}").json()
    assert previous["alarm_name"] == "Low Suction Pressure"
    assert previous["asset_id"] == "AST-1001"
    assert previous["start_time"] < body["start_time"]


def test_alarm_detail_of_a_first_occurrence_has_no_predecessor(client: TestClient) -> None:
    first = client.get("/alarms", params={"sort_order": "asc", "page_size": 1}).json()["data"][0]

    body = client.get(f"/alarms/{first['alarm_id']}").json()

    assert body["recurrence_count_30d"] == 0
    assert body["previous_occurrence_id"] is None


def test_alarm_detail_of_an_unknown_alarm_is_not_found(client: TestClient) -> None:
    response = client.get("/alarms/ALM-999999")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
