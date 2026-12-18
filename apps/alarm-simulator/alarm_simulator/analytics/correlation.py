"""Co-occurrence analysis: which alarms tend to follow which.

The analysis is directional. A pair ``(source, target)`` is supported each
time a target occurrence starts after a source occurrence and within the lag
window. That direction is what lets a caller read a pair as "the source tends
to lead to the target".
"""

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from alarm_simulator.domain import Alarm

MAX_PAIRS: Final = 50
_CONFIDENCE_DECIMALS: Final = 3
_LIFT_DECIMALS: Final = 2
_LAG_DECIMALS: Final = 1


@dataclass(frozen=True, slots=True, order=True)
class AlarmSignature:
    """A configured alarm on a specific asset, as distinct from one occurrence."""

    asset_id: str
    asset_name: str
    alarm_name: str


@dataclass(frozen=True, slots=True)
class CorrelatedPair:
    """How strongly occurrences of ``source`` are followed by ``target``.

    Attributes:
        support: Number of source occurrences followed by the target within
            the lag window.
        confidence: ``support`` divided by all occurrences of the source.
        lift: ``confidence`` divided by the chance of seeing the target in an
            arbitrary window of the same length, taking target occurrences as
            randomly spread over the time range. Above one means the target
            follows the source more often than chance would explain.
        avg_lag_seconds: Mean delay from the source to the first target after
            it, over the supported occurrences.
    """

    source: AlarmSignature
    target: AlarmSignature
    support: int
    confidence: float
    lift: float
    avg_lag_seconds: float


@dataclass(frozen=True, slots=True)
class CorrelationResult:
    """Pairs found, strongest first, and the number of alarms examined."""

    alarms_considered: int
    pairs: tuple[CorrelatedPair, ...]


def _signature_of(alarm: Alarm) -> AlarmSignature:
    return AlarmSignature(alarm.asset_id, alarm.asset_name, alarm.alarm_name)


def _first_lags(
    ordered: Sequence[Alarm], lag_seconds: float
) -> dict[tuple[AlarmSignature, AlarmSignature], list[float]]:
    """Collect, per pair, the delay from each source to its first target."""
    lags: defaultdict[tuple[AlarmSignature, AlarmSignature], list[float]] = defaultdict(list)
    for index, source_alarm in enumerate(ordered):
        source = _signature_of(source_alarm)
        seen: set[AlarmSignature] = set()
        for target_index in range(index + 1, len(ordered)):
            target_alarm = ordered[target_index]
            lag = (target_alarm.start_time - source_alarm.start_time).total_seconds()
            if lag > lag_seconds:
                break
            target = _signature_of(target_alarm)
            if lag <= 0 or target == source or target in seen:
                continue
            seen.add(target)
            lags[(source, target)].append(lag)
    return lags


def correlate_alarms(
    alarms: Sequence[Alarm],
    *,
    start: datetime,
    end: datetime,
    lag_window: timedelta,
    min_support: int,
) -> CorrelationResult:
    """Find alarm pairs where one tends to follow the other.

    Args:
        alarms: The alarms to analyse, already filtered by the caller.
        start: Start of the analysed time range.
        end: End of the analysed time range; with ``start`` it sets the
            baseline rate used for lift.
        lag_window: Longest delay from source to target that still counts.
        min_support: Pairs seen fewer times than this are dropped.

    Returns:
        At most ``MAX_PAIRS`` pairs ordered by support, then confidence, then
        lift, all descending.
    """
    ordered = sorted(alarms, key=lambda alarm: (alarm.start_time, alarm.alarm_id))
    occurrences = Counter(_signature_of(alarm) for alarm in ordered)
    lag_seconds = lag_window.total_seconds()
    range_seconds = (end - start).total_seconds()
    pairs: list[CorrelatedPair] = []
    for (source, target), lags in _first_lags(ordered, lag_seconds).items():
        support = len(lags)
        if support < min_support:
            continue
        confidence = support / occurrences[source]
        chance = 1.0 - math.exp(-occurrences[target] * lag_seconds / range_seconds)
        pairs.append(
            CorrelatedPair(
                source=source,
                target=target,
                support=support,
                confidence=round(confidence, _CONFIDENCE_DECIMALS),
                lift=round(confidence / chance, _LIFT_DECIMALS),
                avg_lag_seconds=round(sum(lags) / support, _LAG_DECIMALS),
            )
        )
    pairs.sort(
        key=lambda pair: (-pair.support, -pair.confidence, -pair.lift, pair.source, pair.target)
    )
    return CorrelationResult(alarms_considered=len(ordered), pairs=tuple(pairs[:MAX_PAIRS]))
