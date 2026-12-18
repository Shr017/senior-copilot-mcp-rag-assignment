"""Time-bucketed alarm metrics and the direction each metric is moving in."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from alarm_simulator.analytics.common import PERCENT, RATIO_DECIMALS, mean
from alarm_simulator.domain import Alarm, AlarmStatus, Severity

MAX_BUCKETS: Final = 5000
STABLE_BAND_PERCENT: Final = 10.0


class Bucket(StrEnum):
    """Width of one point in a trend series."""

    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"


BUCKET_WIDTH: Final[Mapping[Bucket, timedelta]] = {
    Bucket.HOURLY: timedelta(hours=1),
    Bucket.DAILY: timedelta(days=1),
    Bucket.WEEKLY: timedelta(weeks=1),
}


class TrendMetric(StrEnum):
    """Metrics that can be reported per bucket."""

    ALARM_COUNT = "alarm_count"
    AVG_ACK_DELAY = "avg_ack_delay"
    CRITICAL_COUNT = "critical_count"
    ACTIVE_COUNT = "active_count"


class TrendDirection(StrEnum):
    """Which way a metric moved between the two halves of the series."""

    INCREASING = "increasing"
    DECREASING = "decreasing"
    STABLE = "stable"


class TooManyBucketsError(ValueError):
    """The requested range and bucket width would produce an oversized series."""


@dataclass(frozen=True, slots=True)
class TrendPoint:
    """Metric values for the alarms that started in ``[bucket_start, bucket_end)``."""

    bucket_start: datetime
    bucket_end: datetime
    values: Mapping[str, float | None]


@dataclass(frozen=True, slots=True)
class MetricTrend:
    """Direction of a metric and its change between the halves of the series.

    ``change_percent`` is ``None`` when it is undefined: the earlier half
    averaged zero, or one of the halves had no data.
    """

    direction: TrendDirection
    change_percent: float | None


@dataclass(frozen=True, slots=True)
class AlarmTrends:
    """A series of bucketed metric values and the trend of each metric."""

    series: tuple[TrendPoint, ...]
    trend: Mapping[str, MetricTrend]


def _metric_value(metric: TrendMetric, alarms: Sequence[Alarm]) -> float | None:
    match metric:
        case TrendMetric.ALARM_COUNT:
            return len(alarms)
        case TrendMetric.AVG_ACK_DELAY:
            return mean(
                alarm.ack_delay_seconds for alarm in alarms if alarm.ack_delay_seconds is not None
            )
        case TrendMetric.CRITICAL_COUNT:
            return sum(1 for alarm in alarms if alarm.severity is Severity.CRITICAL)
        case TrendMetric.ACTIVE_COUNT:
            return sum(1 for alarm in alarms if alarm.status is AlarmStatus.ACTIVE)


def _half_average(values: Sequence[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return sum(present) / len(present)


def _trend_of(values: Sequence[float | None]) -> MetricTrend:
    """Compare the average of the later half of a series with the earlier half.

    With an odd number of buckets the middle one belongs to neither half, so
    both halves always cover the same length of time.
    """
    half = len(values) // 2
    earlier = _half_average(values[:half])
    later = _half_average(values[len(values) - half :])
    if earlier is None or later is None:
        return MetricTrend(TrendDirection.STABLE, None)
    if earlier == 0:
        if later == 0:
            return MetricTrend(TrendDirection.STABLE, 0.0)
        return MetricTrend(TrendDirection.INCREASING, None)
    change = round(PERCENT * (later - earlier) / earlier, RATIO_DECIMALS)
    if change > STABLE_BAND_PERCENT:
        return MetricTrend(TrendDirection.INCREASING, change)
    if change < -STABLE_BAND_PERCENT:
        return MetricTrend(TrendDirection.DECREASING, change)
    return MetricTrend(TrendDirection.STABLE, change)


def compute_trends(
    alarms: Sequence[Alarm],
    *,
    start: datetime,
    end: datetime,
    bucket: Bucket,
    metrics: Sequence[TrendMetric],
) -> AlarmTrends:
    """Bucket alarms by start time and report each metric per bucket.

    Buckets are aligned to ``start``, not to the calendar, and the last one is
    cut short at ``end``. Alarms outside ``[start, end)`` are ignored.

    Raises:
        TooManyBucketsError: If the series would exceed ``MAX_BUCKETS`` points.
    """
    width = BUCKET_WIDTH[bucket]
    bucket_count = math.ceil((end - start) / width)
    if bucket_count > MAX_BUCKETS:
        raise TooManyBucketsError(
            f"{bucket_count} {bucket.value} buckets exceed the limit of {MAX_BUCKETS}; "
            "use a wider bucket or a shorter time range"
        )
    members: list[list[Alarm]] = [[] for _ in range(bucket_count)]
    for alarm in alarms:
        if start <= alarm.start_time < end:
            members[(alarm.start_time - start) // width].append(alarm)
    series = tuple(
        TrendPoint(
            bucket_start=start + index * width,
            bucket_end=min(start + (index + 1) * width, end),
            values={metric.value: _metric_value(metric, bucket_alarms) for metric in metrics},
        )
        for index, bucket_alarms in enumerate(members)
    )
    trend = {
        metric.value: _trend_of([point.values[metric.value] for point in series])
        for metric in metrics
    }
    return AlarmTrends(series=series, trend=trend)
