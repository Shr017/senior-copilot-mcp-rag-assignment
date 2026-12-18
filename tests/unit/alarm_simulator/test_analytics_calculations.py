"""Tests for the built-in KPI calculations."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from alarm_simulator.analytics.calculations import (
    CALCULATIONS,
    CalculationType,
    run_calculation,
)
from alarm_simulator.domain import Alarm, Severity

DAY = 86_400


def test_operator_response_efficiency_uses_the_acknowledgement_targets(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [
        make_alarm(0, severity=Severity.CRITICAL, ack=100, clear=900),
        make_alarm(10, severity=Severity.HIGH, ack=400, clear=900),
        make_alarm(20, severity=Severity.MEDIUM, ack=600, clear=900),
        make_alarm(30, severity=Severity.LOW, clear=40),
        make_alarm(40, severity=Severity.MEDIUM),
    ]

    outcome = run_calculation(
        CalculationType.OPERATOR_RESPONSE_EFFICIENCY,
        alarms,
        start=t0,
        end=t0 + timedelta(days=1),
        as_of=t0 + timedelta(days=1),
    )

    assert outcome.value == 50.0
    assert outcome.unit == "percent"
    assert outcome.target == 90.0
    assert outcome.meets_target is False
    assert "shift supervisor" in outcome.interpretation
    assert outcome.inputs_used == {
        "alarms_in_scope": 5,
        "alarms_evaluated": 4,
        "acknowledged_within_target": 2,
        "cleared_without_acknowledgement": 1,
    }
    assert [(item.key, item.value) for item in outcome.breakdown] == [
        ("critical", 100.0),
        ("high", 0.0),
        ("medium", 50.0),
    ]


def test_operator_response_efficiency_meets_the_target(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(index, ack=30, clear=300) for index in range(10)]

    outcome = run_calculation(
        CalculationType.OPERATOR_RESPONSE_EFFICIENCY,
        alarms,
        start=t0,
        end=t0 + timedelta(days=1),
        as_of=t0 + timedelta(days=1),
    )

    assert outcome.value == 100.0
    assert outcome.meets_target is True


def test_operator_response_efficiency_between_review_level_and_target(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(index, ack=30, clear=300) for index in range(17)]
    alarms += [make_alarm(100 + index, ack=900, clear=1200) for index in range(3)]

    outcome = run_calculation(
        CalculationType.OPERATOR_RESPONSE_EFFICIENCY,
        alarms,
        start=t0,
        end=t0 + timedelta(days=1),
        as_of=t0 + timedelta(days=1),
    )

    assert outcome.value == 85.0
    assert outcome.meets_target is False
    assert "is below the 90 percent target" in outcome.interpretation
    assert "shift supervisor" not in outcome.interpretation


def test_operator_response_efficiency_does_not_judge_alarms_still_within_target(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0, severity=Severity.LOW)]

    outcome = run_calculation(
        CalculationType.OPERATOR_RESPONSE_EFFICIENCY,
        alarms,
        start=t0,
        end=t0 + timedelta(days=1),
        as_of=t0 + timedelta(seconds=600),
    )

    assert outcome.inputs_used["alarms_evaluated"] == 0
    assert outcome.value is None
    assert outcome.meets_target is None


def test_critical_alarm_density_is_critical_alarms_per_day(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [
        make_alarm(0, severity=Severity.CRITICAL, asset_id="P1"),
        make_alarm(DAY, severity=Severity.CRITICAL, asset_id="P1"),
        make_alarm(DAY + 5, severity=Severity.CRITICAL, asset_id="P2"),
        make_alarm(DAY + 9, severity=Severity.HIGH, asset_id="P2"),
    ]

    outcome = run_calculation(
        CalculationType.CRITICAL_ALARM_DENSITY,
        alarms,
        start=t0,
        end=t0 + timedelta(days=2),
        as_of=t0 + timedelta(days=2),
    )

    assert outcome.value == 1.5
    assert outcome.unit == "critical alarms per day"
    assert outcome.target is None
    assert outcome.meets_target is None
    assert outcome.inputs_used == {"alarms_in_scope": 4, "critical_alarms": 3, "days": 2.0}
    assert [(item.key, item.value) for item in outcome.breakdown] == [("P1", 2.0), ("P2", 1.0)]


def test_alarm_flood_index_is_the_percentage_of_time_in_flood(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(offset) for offset in range(0, 120, 10)]

    outcome = run_calculation(
        CalculationType.ALARM_FLOOD_INDEX,
        alarms,
        start=t0,
        end=t0 + timedelta(seconds=10_000),
        as_of=t0 + timedelta(seconds=10_000),
    )

    assert outcome.value == 6.2
    assert outcome.unit == "percent"
    assert outcome.target == 1.0
    assert outcome.meets_target is False
    assert outcome.inputs_used == {
        "alarms_in_scope": 12,
        "flood_windows": 1,
        "alarms_in_floods": 12,
    }
    assert [(item.key, item.value) for item in outcome.breakdown] == [
        ("2026-06-01T00:00:00Z", 12.0)
    ]


def test_alarm_flood_index_meets_the_target_without_floods(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    outcome = run_calculation(
        CalculationType.ALARM_FLOOD_INDEX,
        [make_alarm(0)],
        start=t0,
        end=t0 + timedelta(days=1),
        as_of=t0 + timedelta(days=1),
    )

    assert outcome.value == 0.0
    assert outcome.meets_target is True
    assert outcome.breakdown == ()


def test_nuisance_alarm_score_is_the_share_of_chattering_and_stale_occurrences(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [
        make_alarm(0, name="Switch", tag="RD-1", clear=10),
        make_alarm(60, name="Switch", tag="RD-1", clear=15),
        make_alarm(120, name="Fault", tag="TK-1", ack=60, clear=5 * 3600),
        make_alarm(180, name="Level", ack=30, clear=600),
        make_alarm(240, name="Level", ack=30, clear=600),
        make_alarm(300, name="Level", ack=30, clear=600),
    ]

    outcome = run_calculation(
        CalculationType.NUISANCE_ALARM_SCORE,
        alarms,
        start=t0,
        end=t0 + timedelta(days=1),
        as_of=t0 + timedelta(days=1),
    )

    assert outcome.value == 50.0
    assert outcome.unit == "percent"
    assert outcome.inputs_used == {
        "alarms_in_scope": 6,
        "chattering_occurrences": 2,
        "stale_occurrences": 1,
    }
    assert [(item.key, item.value) for item in outcome.breakdown] == [
        ("RD-1 Switch", 2.0),
        ("TK-1 Fault", 1.0),
    ]
    assert "RD-1 Switch" in outcome.interpretation


def test_nuisance_alarm_score_is_zero_for_well_behaved_alarms(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    outcome = run_calculation(
        CalculationType.NUISANCE_ALARM_SCORE,
        [make_alarm(0, ack=30, clear=600)],
        start=t0,
        end=t0 + timedelta(days=1),
        as_of=t0 + timedelta(days=1),
    )

    assert outcome.value == 0.0
    assert outcome.breakdown == ()
    assert outcome.interpretation == "No chattering or stale alarm occurrences in the selection."


def test_interpretations_use_the_singular_for_a_single_item(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    period = {"start": t0, "end": t0 + timedelta(days=2), "as_of": t0 + timedelta(days=2)}
    flood = [make_alarm(offset) for offset in range(0, 100, 10)]
    critical = [make_alarm(0, severity=Severity.CRITICAL, asset_id="P1")]

    flood_outcome = run_calculation(CalculationType.ALARM_FLOOD_INDEX, flood, **period)
    density_outcome = run_calculation(CalculationType.CRITICAL_ALARM_DENSITY, critical, **period)

    assert flood_outcome.interpretation.startswith("1 flood window held 10 alarms;")
    assert density_outcome.interpretation == (
        "1 critical alarm, 0.5 per day on average. P1 raised the most, 1."
    )


@pytest.mark.parametrize(
    ("calculation_type", "expected_value"),
    [
        (CalculationType.ALARM_FLOOD_INDEX, 0.0),
        (CalculationType.CRITICAL_ALARM_DENSITY, 0.0),
        (CalculationType.OPERATOR_RESPONSE_EFFICIENCY, None),
        (CalculationType.NUISANCE_ALARM_SCORE, None),
    ],
)
def test_every_calculation_handles_an_empty_scope(
    calculation_type: CalculationType, expected_value: float | None, t0: datetime
) -> None:
    outcome = run_calculation(
        calculation_type, [], start=t0, end=t0 + timedelta(days=1), as_of=t0 + timedelta(days=1)
    )

    assert outcome.value == expected_value
    assert outcome.inputs_used["alarms_in_scope"] == 0


@pytest.mark.parametrize("calculation_type", list(CalculationType))
def test_every_calculation_is_described(calculation_type: CalculationType) -> None:
    spec = CALCULATIONS[calculation_type]

    assert spec.description
    assert spec.output_unit
    assert "def " in spec.code
