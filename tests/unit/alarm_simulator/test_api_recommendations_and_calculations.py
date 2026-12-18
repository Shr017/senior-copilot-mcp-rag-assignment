"""Tests for the recommendation route and the calculation routes."""

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

FILTERS = {
    "unit": "Unit 3",
    "start_time": "2026-05-01T00:00:00Z",
    "end_time": "2026-07-01T00:00:00Z",
}
CALCULATION_TYPES = [
    "alarm_flood_index",
    "critical_alarm_density",
    "operator_response_efficiency",
    "nuisance_alarm_score",
]


def latest_alarm(client: TestClient, **params: str) -> dict[str, Any]:
    response = client.get("/alarms", params={**params, "page_size": 1})
    assert response.status_code == 200, response.text
    alarm = response.json()["data"][0]
    assert isinstance(alarm, dict)
    return alarm


def generate(client: TestClient, calculation_type: str, filters: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        "/calculation-code/generate",
        json={"calculation_type": calculation_type, "filters": filters},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


def test_recommendations_return_the_contract_shape(client: TestClient) -> None:
    alarm = latest_alarm(client, asset_id="AST-1001", severity="high")

    response = client.post(
        "/recommendations/operator-actions", json={"alarm_id": alarm["alarm_id"]}
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "alarm_id",
        "alarm_name",
        "asset_id",
        "asset_name",
        "severity",
        "recommendations",
        "probable_causes",
        "related_alarms",
        "asset_context",
        "historical_pattern",
        "meta",
    }
    assert body["alarm_id"] == alarm["alarm_id"]
    assert (body["alarm_name"], body["asset_id"]) == ("Low Suction Pressure", "AST-1001")
    assert (body["asset_name"], body["severity"]) == ("Boiler Feed Pump 101", "high")
    assert [step["step"] for step in body["recommendations"]] == list(
        range(1, len(body["recommendations"]) + 1)
    )
    assert all(
        set(step) == {"step", "action", "rationale", "category"} for step in body["recommendations"]
    )
    assert {step["category"] for step in body["recommendations"]} <= {
        "immediate",
        "diagnostic",
        "corrective",
        "escalation",
    }
    assert all(set(cause) == {"cause", "likelihood"} for cause in body["probable_causes"])
    assert body["related_alarms"] is None
    assert body["asset_context"] is None
    assert body["historical_pattern"] is None


def test_recommendations_include_the_optional_sections_on_request(client: TestClient) -> None:
    critical = client.get(
        "/alarms", params={"asset_id": "AST-1001", "severity": "critical", "page_size": 100}
    ).json()["data"]
    vibration = next(alarm for alarm in critical if alarm["alarm_name"] == "High Vibration")

    body = client.post(
        "/recommendations/operator-actions",
        json={
            "alarm_id": vibration["alarm_id"],
            "include_related": True,
            "include_asset_context": True,
            "include_historical_pattern": True,
        },
    ).json()

    assert body["asset_context"] == {
        "asset_type": "pump",
        "criticality": "A",
        "site": "NorthPlant",
        "unit": "Unit 1",
        "parent_system": "Boiler Feedwater System",
    }
    assert set(body["historical_pattern"]) == {
        "occurrences_last_90_days",
        "typical_time_to_clear_minutes",
        "most_common_co_alarm",
    }
    assert body["historical_pattern"]["occurrences_last_90_days"] >= 2
    assert body["related_alarms"]
    assert all(
        set(related) == {"alarm_id", "alarm_name", "asset_name", "severity", "start_time"}
        for related in body["related_alarms"]
    )
    assert vibration["alarm_id"] not in {r["alarm_id"] for r in body["related_alarms"]}
    starts = [related["start_time"] for related in body["related_alarms"]]
    assert starts == sorted(starts)
    assert "Low Suction Pressure" in {r["alarm_name"] for r in body["related_alarms"]}


def test_recommendations_for_an_unknown_alarm_are_not_found(client: TestClient) -> None:
    response = client.post("/recommendations/operator-actions", json={"alarm_id": "ALM-999999"})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"alarm_id": "ALM-000001", "include_related": "maybe"},
        {"alarm_id": "ALM-000001", "x": 1},
    ],
)
def test_invalid_recommendation_requests_are_rejected(
    client: TestClient, body: dict[str, Any]
) -> None:
    response = client.post("/recommendations/operator-actions", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("calculation_type", CALCULATION_TYPES)
def test_generate_returns_the_contract_shape(client: TestClient, calculation_type: str) -> None:
    body = generate(client, calculation_type, FILTERS)

    assert set(body) == {
        "calculation_id",
        "calculation_type",
        "language",
        "code",
        "description",
        "output_unit",
        "filters",
        "created_at",
        "meta",
    }
    assert re.fullmatch(r"calc-[0-9a-f]{12}", body["calculation_id"])
    assert body["calculation_type"] == calculation_type
    assert body["language"] == "python"
    assert f"def {calculation_type}(" in body["code"]
    assert body["description"]
    assert body["output_unit"]
    assert body["filters"] == {"site": None, "asset_ids": None, **FILTERS}
    assert body["created_at"].endswith("Z")


@pytest.mark.parametrize("calculation_type", CALCULATION_TYPES)
def test_execute_runs_the_generated_calculation(client: TestClient, calculation_type: str) -> None:
    generated = generate(client, calculation_type, FILTERS)

    response = client.post(
        "/calculation-code/execute", json={"calculation_id": generated["calculation_id"]}
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "calculation_id",
        "calculation_type",
        "status",
        "result",
        "inputs_used",
        "filters",
        "meta",
    }
    assert body["calculation_id"] == generated["calculation_id"]
    assert body["calculation_type"] == calculation_type
    assert body["status"] == "completed"
    assert set(body["result"]) == {
        "value",
        "unit",
        "interpretation",
        "target",
        "meets_target",
        "breakdown",
    }
    assert body["result"]["unit"] == generated["output_unit"]
    assert isinstance(body["result"]["value"], float)
    assert all(set(item) == {"key", "value"} for item in body["result"]["breakdown"])
    assert body["filters"] == generated["filters"]
    unit_3_alarms = client.get("/alarms", params={**FILTERS, "page_size": 1}).json()
    assert body["inputs_used"]["alarms_in_scope"] == unit_3_alarms["pagination"]["total_items"]


def test_execute_can_be_repeated_with_the_same_result(client: TestClient) -> None:
    generated = generate(client, "critical_alarm_density", FILTERS)
    request = {"calculation_id": generated["calculation_id"]}

    first = client.post("/calculation-code/execute", json=request).json()
    second = client.post("/calculation-code/execute", json=request).json()

    assert first["result"] == second["result"]
    assert first["inputs_used"] == second["inputs_used"]


def test_execute_filters_override_the_stored_filters(client: TestClient) -> None:
    generated = generate(client, "critical_alarm_density", FILTERS)
    other_filters = {**FILTERS, "unit": "Unit 5", "site": "EastRefinery", "asset_ids": ["AST-5002"]}

    stored = client.post(
        "/calculation-code/execute", json={"calculation_id": generated["calculation_id"]}
    ).json()
    overridden = client.post(
        "/calculation-code/execute",
        json={"calculation_id": generated["calculation_id"], "filters": other_filters},
    ).json()

    assert stored["filters"]["unit"] == "Unit 3"
    assert overridden["filters"] == other_filters
    assert overridden["inputs_used"] != stored["inputs_used"]
    assert {item["key"] for item in overridden["result"]["breakdown"]} <= {"AST-5002"}


def test_execute_of_an_unknown_calculation_is_not_found(client: TestClient) -> None:
    response = client.post(
        "/calculation-code/execute", json={"calculation_id": "calc-000000000000"}
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert "calc-000000000000" in response.json()["error"]["message"]


def test_submitted_code_is_rejected_not_executed(client: TestClient) -> None:
    generated = generate(client, "alarm_flood_index", FILTERS)
    payload = "__import__('os').system('echo owned')"

    on_generate = client.post(
        "/calculation-code/generate",
        json={"calculation_type": "alarm_flood_index", "filters": FILTERS, "code": payload},
    )
    on_execute = client.post(
        "/calculation-code/execute",
        json={"calculation_id": generated["calculation_id"], "code": payload},
    )
    as_type = client.post(
        "/calculation-code/generate", json={"calculation_type": payload, "filters": FILTERS}
    )

    for response in (on_generate, on_execute, as_type):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"calculation_type": "alarm_flood_index"},
        {"calculation_type": "alarm_flood_index", "filters": {"unit": "Unit 3"}},
        {
            "calculation_type": "alarm_flood_index",
            "filters": {"start_time": "2026-07-01T00:00:00Z", "end_time": "2026-05-01T00:00:00Z"},
        },
        {"calculation_type": "alarm_flood_index", "filters": {**FILTERS, "plant": "North"}},
    ],
)
def test_invalid_generate_requests_are_rejected(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post("/calculation-code/generate", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
