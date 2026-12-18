"""Tests for time-bucketed alarm metrics."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from alarm_simulator.analytics.trends import (
    MAX_BUCKETS,
    Bucket,
    TooManyBucketsError,
    TrendDirection,
    TrendMetric,
    compute_trends,
)
from alarm_simulator.domain import Alarm, Severity

HOUR = 3600


def test_compute_trends_counts_alarms_per_bucket(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [
        make_alarm(0.5 * HOUR),
        make_alarm(2.5 * HOUR, ack=60),
        make_alarm(2.6 * HOUR, ack=120, severity=Severity.CRITICAL),
        make_alarm(3.1 * HOUR),
        make_alarm(3.2 * HOUR),
        make_alarm(3.3 * HOUR),
    ]

    trends = compute_trends(
        alarms,
        start=t0,
        end=t0 + timedelta(hours=4),
        bucket=Bucket.HOURLY,
        metrics=tuple(TrendMetric),
    )

    assert [point.bucket_start for point in trends.series] == [
        t0 + timedelta(hours=offset) for offset in range(4)
    ]
    assert trends.series[0].bucket_end == t0 + timedelta(hours=1)
    assert [point.values["alarm_count"] for point in trends.series] == [1, 0, 2, 3]
    assert [point.values["avg_ack_delay"] for point in trends.series] == [None, None, 90.0, None]
    assert [point.values["critical_count"] for point in trends.series] == [0, 0, 1, 0]
    assert [point.values["active_count"] for point in trends.series] == [1, 0, 0, 3]


def test_compute_trends_compares_the_two_halves(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0.5 * HOUR)] + [make_alarm(offset * HOUR) for offset in (2.1, 2.2, 3.1)]

    trends = compute_trends(
        alarms,
        start=t0,
        end=t0 + timedelta(hours=4),
        bucket=Bucket.HOURLY,
        metrics=(TrendMetric.ALARM_COUNT, TrendMetric.AVG_ACK_DELAY),
    )

    assert trends.trend["alarm_count"].direction is TrendDirection.INCREASING
    assert trends.trend["alarm_count"].change_percent == 200.0
    assert trends.trend["avg_ack_delay"].direction is TrendDirection.STABLE
    assert trends.trend["avg_ack_delay"].change_percent is None


def test_compute_trends_reports_a_decrease(make_alarm: Callable[..., Alarm], t0: datetime) -> None:
    alarms = [make_alarm(offset * HOUR) for offset in (0.1, 0.2, 0.3, 0.4, 1.5)]

    trends = compute_trends(
        alarms,
        start=t0,
        end=t0 + timedelta(hours=2),
        bucket=Bucket.HOURLY,
        metrics=(TrendMetric.ALARM_COUNT,),
    )

    assert trends.trend["alarm_count"].direction is TrendDirection.DECREASING
    assert trends.trend["alarm_count"].change_percent == -75.0


def test_compute_trends_calls_small_changes_stable(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(offset * HOUR) for offset in (0.1, 1.1)]

    trends = compute_trends(
        alarms,
        start=t0,
        end=t0 + timedelta(hours=2),
        bucket=Bucket.HOURLY,
        metrics=(TrendMetric.ALARM_COUNT,),
    )

    assert trends.trend["alarm_count"].direction is TrendDirection.STABLE
    assert trends.trend["alarm_count"].change_percent == 0.0


def test_compute_trends_truncates_the_last_bucket_at_the_range_end(t0: datetime) -> None:
    trends = compute_trends(
        [],
        start=t0,
        end=t0 + timedelta(days=9),
        bucket=Bucket.WEEKLY,
        metrics=(TrendMetric.ALARM_COUNT,),
    )

    assert len(trends.series) == 2
    assert trends.series[1].bucket_start == t0 + timedelta(days=7)
    assert trends.series[1].bucket_end == t0 + timedelta(days=9)


def test_compute_trends_rejects_too_many_buckets(t0: datetime) -> None:
    with pytest.raises(TooManyBucketsError):
        compute_trends(
            [],
            start=t0,
            end=t0 + timedelta(hours=MAX_BUCKETS + 1),
            bucket=Bucket.HOURLY,
            metrics=(TrendMetric.ALARM_COUNT,),
        )
