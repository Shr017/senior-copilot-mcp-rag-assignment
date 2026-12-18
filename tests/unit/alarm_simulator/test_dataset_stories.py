"""Tests that every designed story can be found again through the public API.

The numbers asserted here are those of the default seed and reference time,
which are also the numbers the documentation and demonstrations quote.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient

TIME_RANGE = {"start_time": "2026-05-01T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}
LAST_90_DAYS = {"start_time": "2026-04-02T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}
WHOLE_WINDOW = {"start_time": "2026-03-03T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}
BFP_101 = "AST-1001"
BFP_102 = "AST-1002"


def post(client: TestClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def alarms(client: TestClient, **params: Any) -> list[dict[str, Any]]:
    response = client.get("/alarms", params={**params, "page_size": 500})
    assert response.status_code == 200, response.text
    body = response.json()
    assert not body["pagination"]["has_next"]
    data = body["data"]
    assert isinstance(data, list)
    return data


def counts_by_name(client: TestClient, body: dict[str, Any]) -> dict[str, int]:
    summary = post(client, "/alarms/summary", {**body, "group_by": ["alarm_name"]})
    return {group["key"]["alarm_name"]: group["kpis"]["alarm_count"] for group in summary["groups"]}


def run_calculation(client: TestClient, calculation_type: str, **scope: str) -> dict[str, Any]:
    generated = post(
        client,
        "/calculation-code/generate",
        {"calculation_type": calculation_type, "filters": {**scope, **TIME_RANGE}},
    )
    return post(
        client, "/calculation-code/execute", {"calculation_id": generated["calculation_id"]}
    )


def find_pair(pairs: list[dict[str, Any]], source: str, target: str) -> dict[str, Any]:
    return next(
        pair
        for pair in pairs
        if (pair["source"]["alarm_name"], pair["target"]["alarm_name"]) == (source, target)
    )


def test_bfp_101_has_the_designed_alarm_mix_in_the_last_90_days(client: TestClient) -> None:
    counts = counts_by_name(client, {"asset_ids": [BFP_101], "time_range": LAST_90_DAYS})

    assert counts == {
        "Low Suction Pressure": 22,
        "Low Discharge Flow": 14,
        "High Bearing Temperature": 11,
        "High Vibration": 9,
        "Motor Overload": 4,
        "Seal Leak Detected": 2,
    }


def test_bfp_101_alarm_definitions_have_the_designed_types_and_severities(
    client: TestClient,
) -> None:
    found = {
        alarm["alarm_name"]: (alarm["alarm_type"], alarm["severity"])
        for alarm in alarms(client, asset_id=BFP_101)
    }

    assert found == {
        "Low Suction Pressure": ("process", "high"),
        "Low Discharge Flow": ("process", "medium"),
        "High Vibration": ("device", "critical"),
        "High Bearing Temperature": ("device", "high"),
        "Seal Leak Detected": ("safety", "critical"),
        "Motor Overload": ("device", "medium"),
    }


def test_bfp_101_low_suction_pressure_is_rising(client: TestClient) -> None:
    def low_suction_count(start_time: str, end_time: str) -> int:
        found = alarms(client, asset_id=BFP_101, start_time=start_time, end_time=end_time)
        return sum(1 for alarm in found if alarm["alarm_name"] == "Low Suction Pressure")

    per_30_days = [
        low_suction_count("2026-04-02T00:00:00Z", "2026-05-02T00:00:00Z"),
        low_suction_count("2026-05-02T00:00:00Z", "2026-06-01T00:00:00Z"),
        low_suction_count("2026-06-01T00:00:00Z", "2026-07-01T00:00:00Z"),
    ]
    trends = post(
        client,
        "/alarms/trends",
        {
            "asset_ids": [BFP_101],
            "time_range": TIME_RANGE,
            "severity": ["high"],
            "bucket": "weekly",
            "metrics": ["alarm_count"],
        },
    )

    assert per_30_days == [4, 6, 12]
    assert trends["trend"]["alarm_count"]["direction"] == "increasing"


def test_correlation_finds_the_cavitation_chain_on_bfp_101(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/correlation",
        {
            "asset_ids": [BFP_101],
            "time_range": TIME_RANGE,
            "lag_window_minutes": 15,
            "severity_threshold": "medium",
        },
    )

    strongest = body["pairs"][0]
    assert strongest["source"] == {
        "asset_id": BFP_101,
        "asset_name": "Boiler Feed Pump 101",
        "alarm_name": "Low Suction Pressure",
    }
    assert strongest["target"]["alarm_name"] == "High Vibration"
    assert strongest["support"] == 9
    assert strongest["confidence"] == 0.5
    assert 120 <= strongest["avg_lag_seconds"] <= 600
    assert strongest["lift"] > 10


def test_high_bearing_temperature_follows_high_vibration_on_bfp_101(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/correlation",
        {"asset_ids": [BFP_101], "time_range": TIME_RANGE, "lag_window_minutes": 30},
    )

    pair = find_pair(body["pairs"], "High Vibration", "High Bearing Temperature")
    assert pair["support"] == 8
    assert 600 <= pair["avg_lag_seconds"] <= 1800


def test_the_latest_bfp_101_alarm_is_a_standing_low_suction_pressure(client: TestClient) -> None:
    latest = alarms(client, asset_id=BFP_101)[0]

    assert latest["alarm_name"] == "Low Suction Pressure"
    assert latest["status"] == "acknowledged"
    assert latest["start_time"] == "2026-06-30T21:50:00Z"
    assert latest["cleared_time"] is None
    assert 2.0 < latest["value"] < latest["setpoint"] == 3.0


def test_recommendations_for_low_suction_pressure_follow_the_procedure(
    client: TestClient,
) -> None:
    latest = alarms(client, asset_id=BFP_101)[0]

    body = post(
        client,
        "/recommendations/operator-actions",
        {"alarm_id": latest["alarm_id"], "include_historical_pattern": True},
    )

    actions = [step["action"] for step in body["recommendations"]]
    assert actions[:4] == [
        "Check that DA-110 level is at least 60 percent.",
        "Check the suction strainer differential pressure against the 0.5 bar limit.",
        "If the strainer differential pressure is over the limit, change over to BFP-102.",
        "Raise a work order to clean the suction strainer.",
    ]
    assert "High Vibration follows within 10 minutes" in actions[4]
    assert body["recommendations"][-1]["category"] == "escalation"
    assert "reliability engineer" in actions[-1]
    assert "12 occurrences in 30 days" in body["recommendations"][-1]["rationale"]
    assert body["probable_causes"][0]["cause"].startswith("Suction strainer fouling")
    assert body["historical_pattern"] == {
        "occurrences_last_90_days": 22,
        "typical_time_to_clear_minutes": body["historical_pattern"][
            "typical_time_to_clear_minutes"
        ],
        "most_common_co_alarm": "High Vibration",
    }
    assert 8 <= body["historical_pattern"]["typical_time_to_clear_minutes"] <= 45


def test_recommendations_call_out_cavitation_when_vibration_followed(client: TestClient) -> None:
    vibration = next(
        alarm
        for alarm in alarms(client, asset_id=BFP_101)
        if alarm["alarm_name"] == "High Vibration"
    )
    preceding = next(
        alarm
        for alarm in alarms(client, asset_id=BFP_101, end_time=vibration["start_time"])
        if alarm["alarm_name"] == "Low Suction Pressure"
    )

    body = post(client, "/recommendations/operator-actions", {"alarm_id": preceding["alarm_id"]})

    first = body["recommendations"][0]
    assert first["category"] == "immediate"
    assert "treat it as cavitation and change over to BFP-102 at once" in first["action"]


def test_bfp_102_is_a_quiet_standby_with_one_active_alarm(client: TestClient) -> None:
    everything = alarms(client, asset_id=BFP_102)
    active = alarms(client, asset_id=BFP_102, status="active")

    assert len(everything) == 6
    assert [(alarm["alarm_name"], alarm["severity"]) for alarm in active] == [
        ("Motor Space Heater Fault", "low")
    ]
    assert active[0]["acknowledged_time"] is None


def test_unit_2_flood_follows_the_boiler_trip(client: TestClient) -> None:
    body = post(client, "/alarms/flood-analysis", {"unit": "Unit 2", "time_range": TIME_RANGE})

    largest = body["flood_windows"][0]
    assert largest["start"] == "2026-06-11T03:12:00Z"
    assert largest["alarm_count"] == 40
    assert largest["peak_count_in_window"] == 40
    assert largest["top_assets"][0] == {
        "asset_id": "AST-2001",
        "asset_name": "Boiler 2",
        "count": 20,
    }
    assert len(largest["top_assets"]) >= 4
    in_window = alarms(
        client,
        unit="Unit 2",
        start_time=largest["start"],
        end_time=largest["end"],
        sort_order="asc",
    )
    assert in_window[0]["alarm_name"] == "Boiler Trip"
    assert in_window[0]["severity"] == "critical"
    assert in_window[-1]["start_time"] <= "2026-06-11T03:22:00Z"


def test_there_are_smaller_floods_as_well(client: TestClient) -> None:
    unit_2 = post(client, "/alarms/flood-analysis", {"unit": "Unit 2", "time_range": TIME_RANGE})
    unit_3 = post(client, "/alarms/flood-analysis", {"unit": "Unit 3", "time_range": TIME_RANGE})

    assert [window["alarm_count"] for window in unit_2["flood_windows"]] == [40, 14]
    assert unit_2["flood_windows"][1]["start"] == "2026-05-15T14:41:00Z"
    assert [window["alarm_count"] for window in unit_3["flood_windows"]] == [18]
    assert unit_3["flood_windows"][0]["start"] == "2026-05-29T09:27:00Z"


@pytest.mark.parametrize("unit", ["Unit 1", "Unit 4", "Unit 5"])
def test_routine_operation_causes_no_floods(client: TestClient, unit: str) -> None:
    body = post(client, "/alarms/flood-analysis", {"unit": unit, "time_range": WHOLE_WINDOW})

    assert body["flood_windows"] == []
    assert body["percent_time_in_flood"] == 0.0


def test_rationalization_flags_the_stale_unit_1_alarms(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/rationalization-candidates",
        {
            "site": "NorthPlant",
            "unit": "Unit 1",
            "time_range": TIME_RANGE,
            "stale_minutes_threshold": 180,
            "recurrence_threshold": 6,
        },
    )

    stale = {
        (candidate["asset_name"], candidate["alarm_name"]): candidate
        for candidate in body["candidates"]
        if "stale" in candidate["reasons"]
    }
    assert set(stale) == {
        ("Storage Tank 105", "Level Transmitter Fault"),
        ("Feedwater Control Valve 115", "Valve Position Deviation"),
        ("Boiler Feed Pump 102", "Motor Space Heater Fault"),
    }
    tank = stale[("Storage Tank 105", "Level Transmitter Fault")]
    valve = stale[("Feedwater Control Valve 115", "Valve Position Deviation")]
    assert (tank["occurrence_count"], tank["stale_count"]) == (7, 7)
    assert (valve["occurrence_count"], valve["stale_count"]) == (6, 6)
    assert "shelve the alarm under an authorised permit" in tank["suggested_action"]


def test_the_stale_unit_1_alarms_are_still_standing_unacknowledged(client: TestClient) -> None:
    active = {
        (alarm["tag"], alarm["alarm_name"]): alarm
        for alarm in alarms(client, unit="Unit 1", status="active")
    }

    assert active[("TK-105", "Level Transmitter Fault")]["start_time"] == "2026-06-29T22:00:00Z"
    assert active[("FCV-115", "Valve Position Deviation")]["start_time"] == "2026-06-30T15:00:00Z"


def test_rationalization_flags_the_chattering_reflux_drum_switch(client: TestClient) -> None:
    body = post(
        client,
        "/alarms/rationalization-candidates",
        {"unit": "Unit 4", "time_range": TIME_RANGE, "recurrence_threshold": 8},
    )

    top = body["candidates"][0]
    assert (top["asset_name"], top["alarm_name"]) == ("Reflux Drum 402", "High Level Switch")
    assert top["reasons"] == ["recurring", "chattering"]
    assert top["occurrence_count"] == top["chattering_count"] == 66
    assert top["avg_duration_seconds"] < 60
    assert top["avg_ack_delay_seconds"] is None
    assert top["score"] == 75.0
    assert "deadband" in top["suggested_action"]
    chattering = [c for c in body["candidates"] if "chattering" in c["reasons"]]
    assert chattering == [top]


def test_surge_is_followed_by_high_discharge_temperature_on_both_compressors(
    client: TestClient,
) -> None:
    body = post(
        client,
        "/alarms/correlation",
        {
            "asset_ids": ["AST-3001", "AST-3004"],
            "time_range": WHOLE_WINDOW,
            "severity_threshold": "high",
        },
    )

    followed = {
        pair["source"]["asset_id"]: pair
        for pair in body["pairs"]
        if (pair["source"]["alarm_name"], pair["target"]["alarm_name"])
        == ("Surge Detected", "High Discharge Temperature")
        and pair["source"]["asset_id"] == pair["target"]["asset_id"]
    }
    assert followed["AST-3001"]["support"] >= 8
    assert followed["AST-3004"]["support"] >= 6
    assert all(180 <= pair["avg_lag_seconds"] <= 720 for pair in followed.values())


def test_every_compressor_has_alarms(client: TestClient) -> None:
    for asset_id in ("AST-2003", "AST-2004", "AST-3001", "AST-3004"):
        latest = client.get("/alarms", params={"asset_id": asset_id, "page_size": 1}).json()
        assert latest["pagination"]["total_items"] > 50, asset_id


def test_unit_5_motors_raise_the_designed_safety_and_device_alarms(client: TestClient) -> None:
    summary = post(
        client,
        "/alarms/summary",
        {
            "unit": "Unit 5",
            "time_range": TIME_RANGE,
            "alarm_types": ["safety", "device"],
            "group_by": ["asset_id", "alarm_name"],
        },
    )
    motor_alarms = {
        group["key"]["alarm_name"]
        for group in summary["groups"]
        if group["key"]["asset_id"] in {"AST-5001", "AST-5002", "AST-5003"}
    }

    assert motor_alarms == {
        "High Winding Temperature",
        "Motor Overload",
        "Emergency Stop Activated",
        "Bearing Vibration High",
    }


def test_bearing_vibration_leads_to_a_hot_winding_on_the_crude_charge_pump_motor(
    client: TestClient,
) -> None:
    body = post(
        client,
        "/alarms/correlation",
        {
            "asset_ids": ["AST-5001", "AST-5002", "AST-5003"],
            "time_range": WHOLE_WINDOW,
            "severity_threshold": "high",
        },
    )

    strongest = body["pairs"][0]
    assert strongest["source"] == {
        "asset_id": "AST-5002",
        "asset_name": "Crude Charge Pump Motor 502",
        "alarm_name": "Bearing Vibration High",
    }
    assert strongest["target"]["alarm_name"] == "High Winding Temperature"
    assert strongest["support"] == 7


def test_east_refinery_has_several_active_alarms(client: TestClient) -> None:
    active = alarms(client, site="EastRefinery", status="active")

    assert len(active) >= 5
    assert {(alarm["tag"], alarm["alarm_name"]) for alarm in active} >= {
        ("CCP-510", "Low Discharge Pressure"),
        ("CTM-501", "Bearing Vibration High"),
        ("CPM-502", "High Winding Temperature"),
        ("DS-520", "High Interface Level"),
        ("FKD-530", "High Level"),
    }
    assert active[0]["alarm_name"] == "High Level"
    assert active[0]["severity"] == "critical"


def test_south_plant_response_efficiency_is_between_75_and_85_percent(
    client: TestClient,
) -> None:
    body = run_calculation(client, "operator_response_efficiency", site="SouthPlant")

    result = body["result"]
    assert 75.0 <= result["value"] <= 85.0
    assert result["target"] == 90.0
    assert result["meets_target"] is False
    assert {item["key"] for item in result["breakdown"]} == {"critical", "high", "medium", "low"}
    assert body["inputs_used"]["cleared_without_acknowledgement"] == 66
    assert body["inputs_used"]["alarms_evaluated"] == body["inputs_used"]["alarms_in_scope"] - 66


def test_unit_4_nuisance_score_is_driven_by_the_chattering_switch(client: TestClient) -> None:
    body = run_calculation(client, "nuisance_alarm_score", unit="Unit 4")

    assert body["result"]["breakdown"][0] == {"key": "RD-402 High Level Switch", "value": 66.0}
    assert body["inputs_used"]["chattering_occurrences"] == 66
    assert 15.0 <= body["result"]["value"] <= 30.0


def test_unit_3_flood_index_reflects_its_one_flood(client: TestClient) -> None:
    body = run_calculation(client, "alarm_flood_index", unit="Unit 3")

    assert body["inputs_used"]["flood_windows"] == 1
    assert body["inputs_used"]["alarms_in_floods"] == 18
    assert 0.0 < body["result"]["value"] <= 1.0
    assert body["result"]["meets_target"] is True


def test_every_status_can_be_listed(client: TestClient) -> None:
    for status, minimum in (("active", 8), ("acknowledged", 8), ("shelved", 5), ("cleared", 2500)):
        found = client.get("/alarms", params={"status": status, "page_size": 1}).json()
        assert found["pagination"]["total_items"] >= minimum, status
