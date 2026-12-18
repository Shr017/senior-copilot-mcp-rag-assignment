"""Tests for alarm co-occurrence analysis."""

import math
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from alarm_simulator.analytics.correlation import MAX_PAIRS, correlate_alarms
from alarm_simulator.domain import Alarm

DAY = timedelta(days=1)
LAG = timedelta(minutes=10)


def test_correlate_alarms_measures_support_confidence_lift_and_lag(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [
        make_alarm(0, name="A"),
        make_alarm(120, name="B"),
        make_alarm(3600, name="A"),
        make_alarm(3900, name="B"),
        make_alarm(7200, name="A"),
    ]

    result = correlate_alarms(alarms, start=t0, end=t0 + DAY, lag_window=LAG, min_support=1)

    assert result.alarms_considered == 5
    assert len(result.pairs) == 1
    pair = result.pairs[0]
    assert (pair.source.alarm_name, pair.target.alarm_name) == ("A", "B")
    assert pair.source.asset_id == "AST-1"
    assert pair.support == 2
    assert pair.confidence == pytest.approx(2 / 3, abs=1e-3)
    assert pair.avg_lag_seconds == 210.0
    chance_of_b_in_window = 1 - math.exp(-2 * LAG.total_seconds() / DAY.total_seconds())
    assert pair.lift == pytest.approx((2 / 3) / chance_of_b_in_window, abs=1e-2)


def test_correlate_alarms_counts_each_source_occurrence_once(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0, name="A"), make_alarm(60, name="B"), make_alarm(180, name="B")]

    result = correlate_alarms(alarms, start=t0, end=t0 + DAY, lag_window=LAG, min_support=1)

    forward = next(pair for pair in result.pairs if pair.source.alarm_name == "A")
    assert forward.support == 1
    assert forward.avg_lag_seconds == 60.0


def test_correlate_alarms_ignores_targets_outside_the_lag_window(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0, name="A"), make_alarm(601, name="B")]

    result = correlate_alarms(alarms, start=t0, end=t0 + DAY, lag_window=LAG, min_support=1)

    assert result.pairs == ()


def test_correlate_alarms_treats_the_same_alarm_on_two_assets_as_two_signatures(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0, name="A", asset_id="P1"), make_alarm(30, name="A", asset_id="P2")]

    result = correlate_alarms(alarms, start=t0, end=t0 + DAY, lag_window=LAG, min_support=1)

    assert [(pair.source.asset_id, pair.target.asset_id) for pair in result.pairs] == [("P1", "P2")]


def test_correlate_alarms_applies_minimum_support(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0, name="A"), make_alarm(60, name="B")]

    result = correlate_alarms(alarms, start=t0, end=t0 + DAY, lag_window=LAG, min_support=2)

    assert result.pairs == ()


def test_correlate_alarms_sorts_by_support_and_caps_the_number_of_pairs(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(index, name=f"N{index:03d}") for index in range(12)]
    alarms += [make_alarm(5000, name="A"), make_alarm(5060, name="B")]
    alarms += [make_alarm(9000, name="A"), make_alarm(9060, name="B")]

    result = correlate_alarms(alarms, start=t0, end=t0 + DAY, lag_window=LAG, min_support=1)

    assert len(result.pairs) == MAX_PAIRS
    assert (result.pairs[0].source.alarm_name, result.pairs[0].target.alarm_name) == ("A", "B")
    assert result.pairs[0].support == 2
