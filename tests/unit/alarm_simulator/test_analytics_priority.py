"""Tests for alarm priority scoring."""

from collections.abc import Callable

import pytest

from alarm_simulator.analytics.priority import score_alarm
from alarm_simulator.domain import Alarm, AlarmType, Criticality, Severity


def test_score_alarm_gives_the_maximum_to_the_worst_case(make_alarm: Callable[..., Alarm]) -> None:
    alarm = make_alarm(severity=Severity.CRITICAL, alarm_type=AlarmType.SAFETY)

    score = score_alarm(alarm, Criticality.A, recurrence_count_30d=10)

    assert score.priority_score == 100.0
    assert score.priority_band == "P1"
    assert score.recommended_response_time_minutes == 2
    assert score.alarm_id == alarm.alarm_id


def test_score_alarm_adds_up_weighted_factors(make_alarm: Callable[..., Alarm]) -> None:
    alarm = make_alarm(severity=Severity.LOW, alarm_type=AlarmType.SYSTEM, ack=10, clear=60)

    score = score_alarm(alarm, Criticality.C, recurrence_count_30d=0)

    contributions = {factor.name: factor.contribution for factor in score.factors}
    assert contributions == {
        "severity": 8.0,
        "asset_criticality": 7.5,
        "recurrence": 0.0,
        "alarm_type": 3.0,
        "alarm_state": 0.0,
    }
    assert score.priority_score == 18.5
    assert score.priority_band == "P4"
    assert score.recommended_response_time_minutes == 30


def test_score_alarm_factor_weights_sum_to_one(make_alarm: Callable[..., Alarm]) -> None:
    score = score_alarm(make_alarm(), Criticality.B, recurrence_count_30d=3)

    assert sum(factor.weight for factor in score.factors) == pytest.approx(1.0)
    assert score.priority_score == pytest.approx(
        sum(factor.contribution for factor in score.factors)
    )


def test_score_alarm_caps_the_recurrence_factor(make_alarm: Callable[..., Alarm]) -> None:
    score = score_alarm(make_alarm(), Criticality.B, recurrence_count_30d=40)

    recurrence = next(factor for factor in score.factors if factor.name == "recurrence")
    assert recurrence.value == 1.0
    assert "40" in recurrence.detail


@pytest.mark.parametrize(
    ("severity", "criticality", "band", "minutes"),
    [
        (Severity.CRITICAL, Criticality.A, "P1", 2),
        (Severity.HIGH, Criticality.A, "P2", 5),
        (Severity.MEDIUM, Criticality.B, "P3", 10),
        (Severity.LOW, Criticality.C, "P4", 30),
    ],
)
def test_score_alarm_maps_scores_to_bands(
    make_alarm: Callable[..., Alarm],
    severity: Severity,
    criticality: Criticality,
    band: str,
    minutes: int,
) -> None:
    score = score_alarm(make_alarm(severity=severity), criticality, recurrence_count_30d=0)

    assert score.priority_band == band
    assert score.recommended_response_time_minutes == minutes
