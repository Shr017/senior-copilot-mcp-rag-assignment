"""Tests for the analytics routes: contract shapes, defaults and validation."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

TIME_RANGE = {"start_time": "2026-05-01T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}
ALL_KPIS = [
    "alarm_count",
    "recurring_rate",
    "avg_ack_delay",
    "critical_count",
    "suppression_candidate_rate",
    "active_count",
    "avg_duration",
]


def post(client: TestClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def count_alarms(client: TestClient, **params: str) -> int:
    response = client.get("/alarms", params={**TIME_RANGE, **params, "page_size": 1})
    assert response.status_code == 200, response.text
    return int(response.json()["pagination"]["total_items"])


def test_summary_defaults_to_the_alarm_count_without_groups(client: TestClient) -> None:
    body = post(client, "/alarms/summary", {"time_range": TIME_RANGE})

    assert set(body) == {"time_range", "group_by", "kpis", "totals", "groups", "meta"}
    assert body["time_range"] == TIME_RANGE
    assert body["group_by"] == []
    assert body["kpis"] == ["alarm_count"]
    assert body["totals"] == {"alarm_count": count_alarms(client)}
    assert body["groups"] == []


def test_summary_groups_agree_with_the_alarm_list(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/summary",
        {"unit": "Unit 2", "time_range": TIME_RANGE, "group_by": ["severity"], "kpis": ALL_KPIS},
    )

    assert set(body["totals"]) == set(ALL_KPIS)
    assert body["totals"]["alarm_count"] == count_alarms(client, unit="Unit 2")
    counts = [group["kpis"]["alarm_count"] for group in body["groups"]]
    assert counts == sorted(counts, reverse=True)
    assert sum(counts) == body["totals"]["alarm_count"]
    for group in body["groups"]:
        severity = group["key"]["severity"]
        assert group["kpis"]["alarm_count"] == count_alarms(
            client, unit="Unit 2", severity=severity
        )
        assert set(group["kpis"]) == set(ALL_KPIS)
    critical = next(g for g in body["groups"] if g["key"] == {"severity": "critical"})
    assert critical["kpis"]["critical_count"] == critical["kpis"]["alarm_count"]
    assert body["totals"]["critical_count"] == critical["kpis"]["alarm_count"]


def test_summary_applies_every_filter(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/summary",
        {
            "site": "EastRefinery",
            "unit": "Unit 5",
            "asset_ids": ["AST-5002", "AST-5004"],
            "time_range": TIME_RANGE,
            "severity": ["high", "critical"],
            "alarm_types": ["device", "safety"],
            "status": ["cleared"],
            "group_by": ["asset_id", "alarm_type", "status"],
        },
    )

    assert body["groups"]
    for group in body["groups"]:
        assert group["key"]["asset_id"] in {"AST-5002", "AST-5004"}
        assert group["key"]["alarm_type"] in {"device", "safety"}
        assert group["key"]["status"] == "cleared"


def test_summary_of_an_empty_selection_is_a_success(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/summary",
        {"asset_ids": ["AST-9999"], "time_range": TIME_RANGE, "kpis": ALL_KPIS},
    )

    assert body["totals"]["alarm_count"] == 0
    assert body["totals"]["avg_ack_delay"] is None
    assert body["groups"] == []


def test_trends_returns_one_point_per_bucket(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/trends",
        {
            "site": "SouthPlant",
            "time_range": TIME_RANGE,
            "metrics": ["alarm_count", "active_count"],
        },
    )

    assert set(body) == {"time_range", "bucket", "metrics", "series", "trend", "meta"}
    assert body["bucket"] == "daily"
    assert len(body["series"]) == 61
    assert body["series"][0]["bucket_start"] == "2026-05-01T00:00:00Z"
    assert body["series"][0]["bucket_end"] == "2026-05-02T00:00:00Z"
    assert body["series"][-1]["bucket_end"] == "2026-07-01T00:00:00Z"
    assert all(set(point["values"]) == {"alarm_count", "active_count"} for point in body["series"])
    total = sum(point["values"]["alarm_count"] for point in body["series"])
    assert total == count_alarms(client, site="SouthPlant")
    assert set(body["trend"]) == {"alarm_count", "active_count"}
    assert set(body["trend"]["alarm_count"]) == {"direction", "change_percent"}


@pytest.mark.parametrize(("bucket", "points"), [("hourly", 61 * 24), ("daily", 61), ("weekly", 9)])
def test_trends_supports_every_bucket_width(client: TestClient, bucket: str, points: int) -> None:
    body = post(client, "/alarms/trends", {"time_range": TIME_RANGE, "bucket": bucket})

    assert body["metrics"] == ["alarm_count"]
    assert len(body["series"]) == points


def test_trends_refuses_an_oversized_series(client: TestClient) -> None:
    response = client.post(
        "/alarms/trends",
        json={
            "time_range": {
                "start_time": "2020-01-01T00:00:00Z",
                "end_time": "2026-07-01T00:00:00Z",
            },
            "bucket": "hourly",
        },
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_REQUEST"
    assert "wider bucket" in response.json()["error"]["message"]


def test_correlation_returns_the_contract_shape(client: TestClient) -> None:
    body = post(
        client, "/alarms/correlation", {"asset_ids": ["AST-1001"], "time_range": TIME_RANGE}
    )

    assert set(body) == {
        "time_range",
        "correlation_method",
        "lag_window_minutes",
        "severity_threshold",
        "alarms_considered",
        "pairs",
        "meta",
    }
    assert body["correlation_method"] == "cooccurrence"
    assert body["lag_window_minutes"] == 15
    assert body["severity_threshold"] == "low"
    assert body["alarms_considered"] == count_alarms(client, asset_id="AST-1001")
    assert 0 < len(body["pairs"]) <= 50
    supports = [pair["support"] for pair in body["pairs"]]
    assert supports == sorted(supports, reverse=True)
    pair = body["pairs"][0]
    assert set(pair) == {"source", "target", "support", "confidence", "lift", "avg_lag_seconds"}
    assert set(pair["source"]) == {"asset_id", "asset_name", "alarm_name"}
    assert 0 < pair["confidence"] <= 1
    assert 0 < pair["avg_lag_seconds"] <= 15 * 60


def test_correlation_respects_threshold_lag_and_support(client: TestClient) -> None:
    loose = post(
        client, "/alarms/correlation", {"asset_ids": ["AST-1001"], "time_range": TIME_RANGE}
    )
    strict = post(
        client,
        "/alarms/correlation",
        {
            "asset_ids": ["AST-1001"],
            "time_range": TIME_RANGE,
            "severity_threshold": "critical",
            "lag_window_minutes": 5,
            "min_support": 3,
        },
    )

    assert strict["alarms_considered"] < loose["alarms_considered"]
    assert len(strict["pairs"]) < len(loose["pairs"])
    assert all(pair["support"] >= 3 for pair in strict["pairs"])
    assert all(pair["avg_lag_seconds"] <= 300 for pair in strict["pairs"])


def test_flood_analysis_returns_the_contract_shape(client: TestClient) -> None:
    body = post(client, "/alarms/flood-analysis", {"unit": "Unit 2", "time_range": TIME_RANGE})

    assert set(body) == {
        "unit",
        "site",
        "time_range",
        "threshold_count",
        "rolling_window_minutes",
        "flood_windows",
        "total_flood_windows",
        "total_alarms_in_floods",
        "percent_time_in_flood",
        "meta",
    }
    assert (body["unit"], body["site"]) == ("Unit 2", None)
    assert (body["threshold_count"], body["rolling_window_minutes"]) == (10, 10)
    assert body["total_flood_windows"] == len(body["flood_windows"])
    window = body["flood_windows"][0]
    assert set(window) == {
        "start",
        "end",
        "alarm_count",
        "peak_count_in_window",
        "top_alarms",
        "top_assets",
    }
    assert set(window["top_alarms"][0]) == {"alarm_name", "asset_name", "count"}
    assert set(window["top_assets"][0]) == {"asset_id", "asset_name", "count"}
    assert 0 < body["percent_time_in_flood"] < 1


def test_flood_window_bounds_select_exactly_its_alarms(client: TestClient) -> None:
    body = post(client, "/alarms/flood-analysis", {"unit": "Unit 2", "time_range": TIME_RANGE})

    for window in body["flood_windows"]:
        listed = client.get(
            "/alarms",
            params={"unit": "Unit 2", "start_time": window["start"], "end_time": window["end"]},
        ).json()
        assert listed["pagination"]["total_items"] == window["alarm_count"]


def test_flood_analysis_accepts_a_site_and_a_higher_threshold(client: TestClient) -> None:
    by_site = post(
        client, "/alarms/flood-analysis", {"site": "NorthPlant", "time_range": TIME_RANGE}
    )
    demanding = post(
        client,
        "/alarms/flood-analysis",
        {"site": "NorthPlant", "time_range": TIME_RANGE, "threshold_count": 30},
    )

    assert by_site["site"] == "NorthPlant"
    assert by_site["total_flood_windows"] >= 2
    assert demanding["total_flood_windows"] == 1
    assert demanding["flood_windows"][0]["alarm_count"] >= 30


def test_rationalization_returns_the_contract_shape(client: TestClient) -> None:
    body = post(
        client, "/alarms/rationalization-candidates", {"unit": "Unit 4", "time_range": TIME_RANGE}
    )

    assert set(body) == {
        "time_range",
        "recurrence_threshold",
        "stale_minutes_threshold",
        "candidates",
        "total_candidates",
        "meta",
    }
    assert (body["recurrence_threshold"], body["stale_minutes_threshold"]) == (5, 180)
    assert body["total_candidates"] == len(body["candidates"]) > 0
    scores = [candidate["score"] for candidate in body["candidates"]]
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= score <= 100 for score in scores)
    assert set(body["candidates"][0]) == {
        "asset_id",
        "asset_name",
        "alarm_name",
        "alarm_type",
        "severity",
        "occurrence_count",
        "chattering_count",
        "stale_count",
        "avg_ack_delay_seconds",
        "avg_duration_seconds",
        "reasons",
        "suggested_action",
        "score",
    }
    for candidate in body["candidates"]:
        assert candidate["reasons"]
        assert set(candidate["reasons"]) <= {"recurring", "stale", "chattering"}
        assert ("recurring" in candidate["reasons"]) == (candidate["occurrence_count"] >= 5)


def test_rationalization_thresholds_change_the_result(client: TestClient) -> None:
    scope = {"asset_ids": ["AST-1001"], "time_range": TIME_RANGE}
    default = post(client, "/alarms/rationalization-candidates", scope)
    demanding = post(
        client, "/alarms/rationalization-candidates", {**scope, "recurrence_threshold": 15}
    )

    assert len(default["candidates"]) > len(demanding["candidates"])
    assert [candidate["alarm_name"] for candidate in demanding["candidates"]] == [
        "Low Suction Pressure"
    ]


def test_priority_score_returns_the_contract_shape(client: TestClient) -> None:
    alarm = client.get(
        "/alarms", params={"asset_id": "AST-1001", "severity": "high", "page_size": 1}
    ).json()["data"][0]

    body = post(client, "/alarms/priority-score", {"alarm_id": alarm["alarm_id"]})

    assert set(body) == {
        "alarm_id",
        "asset_id",
        "asset_name",
        "alarm_name",
        "priority_score",
        "priority_band",
        "factors",
        "recommended_response_time_minutes",
        "meta",
    }
    assert body["alarm_id"] == alarm["alarm_id"]
    assert body["alarm_name"] == "Low Suction Pressure"
    assert [factor["name"] for factor in body["factors"]] == [
        "severity",
        "asset_criticality",
        "recurrence",
        "alarm_type",
        "alarm_state",
    ]
    assert set(body["factors"][0]) == {"name", "weight", "value", "contribution", "detail"}
    assert body["priority_score"] == 82.0
    assert body["priority_band"] == "P1"
    assert body["recommended_response_time_minutes"] == 2


def test_priority_score_of_an_unknown_alarm_is_not_found(client: TestClient) -> None:
    response = client.post("/alarms/priority-score", json={"alarm_id": "ALM-999999"})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_kpi_definitions_describe_every_kpi(client: TestClient) -> None:
    response = client.get("/analytics/kpi-definitions")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"kpis", "meta"}
    names = [kpi["name"] for kpi in body["kpis"]]
    assert len(names) == len(set(names))
    assert set(names) == {
        *ALL_KPIS,
        "alarm_flood_index",
        "critical_alarm_density",
        "operator_response_efficiency",
        "nuisance_alarm_score",
    }
    for kpi in body["kpis"]:
        assert set(kpi) == {
            "name",
            "display_name",
            "description",
            "formula",
            "unit",
            "target",
            "source",
        }
    efficiency = next(k for k in body["kpis"] if k["name"] == "operator_response_efficiency")
    assert "90 percent" in efficiency["target"]
    assert "80 percent" in efficiency["target"]


@pytest.mark.parametrize(
    ("path", "body", "field"),
    [
        ("/alarms/summary", {}, "body.time_range"),
        ("/alarms/summary", {"time_range": TIME_RANGE, "kpis": []}, "body.kpis"),
        ("/alarms/summary", {"time_range": TIME_RANGE, "group_by": ["colour"]}, "body.group_by.0"),
        ("/alarms/summary", {"time_range": TIME_RANGE, "severity": ["urgent"]}, "body.severity.0"),
        ("/alarms/summary", {"time_range": TIME_RANGE, "asset_ids": []}, "body.asset_ids"),
        ("/alarms/summary", {"time_range": TIME_RANGE, "typo": 1}, "body.typo"),
        (
            "/alarms/summary",
            {
                "time_range": {
                    "start_time": TIME_RANGE["end_time"],
                    "end_time": "2026-05-01T00:00:00Z",
                }
            },
            "body.time_range",
        ),
        (
            "/alarms/summary",
            {
                "time_range": {
                    "start_time": "2026-05-01T00:00:00Z",
                    "end_time": "2026-05-01T00:00:00Z",
                }
            },
            "body.time_range",
        ),
        (
            "/alarms/summary",
            {"time_range": {"start_time": 1_780_000_000, "end_time": "2026-07-01T00:00:00Z"}},
            "body.time_range.start_time",
        ),
        ("/alarms/trends", {"time_range": TIME_RANGE, "bucket": "monthly"}, "body.bucket"),
        ("/alarms/trends", {"time_range": TIME_RANGE, "metrics": ["speed"]}, "body.metrics.0"),
        ("/alarms/correlation", {"time_range": TIME_RANGE}, "body.asset_ids"),
        ("/alarms/correlation", {"time_range": TIME_RANGE, "asset_ids": []}, "body.asset_ids"),
        (
            "/alarms/correlation",
            {"time_range": TIME_RANGE, "asset_ids": [f"AST-{n}" for n in range(21)]},
            "body.asset_ids",
        ),
        (
            "/alarms/correlation",
            {"time_range": TIME_RANGE, "asset_ids": ["AST-1001"], "correlation_method": "pearson"},
            "body.correlation_method",
        ),
        (
            "/alarms/correlation",
            {"time_range": TIME_RANGE, "asset_ids": ["AST-1001"], "lag_window_minutes": 0},
            "body.lag_window_minutes",
        ),
        (
            "/alarms/correlation",
            {"time_range": TIME_RANGE, "asset_ids": ["AST-1001"], "lag_window_minutes": 241},
            "body.lag_window_minutes",
        ),
        (
            "/alarms/correlation",
            {"time_range": TIME_RANGE, "asset_ids": ["AST-1001"], "min_support": 0},
            "body.min_support",
        ),
        ("/alarms/flood-analysis", {"time_range": TIME_RANGE}, "body"),
        (
            "/alarms/flood-analysis",
            {"unit": "Unit 2", "time_range": TIME_RANGE, "threshold_count": 1},
            "body.threshold_count",
        ),
        (
            "/alarms/flood-analysis",
            {"unit": "Unit 2", "time_range": TIME_RANGE, "rolling_window_minutes": 0},
            "body.rolling_window_minutes",
        ),
        (
            "/alarms/rationalization-candidates",
            {"time_range": TIME_RANGE, "recurrence_threshold": 0},
            "body.recurrence_threshold",
        ),
        (
            "/alarms/rationalization-candidates",
            {"time_range": TIME_RANGE, "stale_minutes_threshold": 0},
            "body.stale_minutes_threshold",
        ),
        ("/alarms/priority-score", {}, "body.alarm_id"),
        ("/alarms/priority-score", {"alarm_id": ""}, "body.alarm_id"),
    ],
)
def test_invalid_analytics_requests_are_rejected(
    client: TestClient, path: str, body: dict[str, Any], field: str
) -> None:
    response = client.post(path, json=body)

    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert field in {detail["field"] for detail in error["details"]}
