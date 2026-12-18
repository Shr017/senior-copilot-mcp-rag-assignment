"""Definitions that several analyses share: targets, thresholds and small maths.

Keeping the definition of a chattering or stale alarm in one place means the
summary KPIs, the rationalization search and the nuisance score cannot drift
apart.
"""

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import Final

from alarm_simulator.domain import Alarm, Severity

ACK_TARGET_SECONDS: Final[Mapping[Severity, int]] = {
    Severity.CRITICAL: 120,
    Severity.HIGH: 300,
    Severity.MEDIUM: 600,
    Severity.LOW: 1800,
}
CHATTER_MAX_DURATION_SECONDS: Final = 60
DEFAULT_STALE_THRESHOLD: Final = timedelta(minutes=180)
PERCENT: Final = 100.0
RATIO_DECIMALS: Final = 2


def mean(values: Iterable[float]) -> float | None:
    """Return the arithmetic mean rounded for display, or ``None`` when empty."""
    collected = list(values)
    if not collected:
        return None
    return round(sum(collected) / len(collected), RATIO_DECIMALS)


def percentage(part: float, whole: float) -> float:
    """Return ``part`` as a percentage of ``whole``; zero when ``whole`` is zero."""
    if whole == 0:
        return 0.0
    return round(PERCENT * part / whole, RATIO_DECIMALS)


def counted(count: int, noun: str) -> str:
    """Return ``count`` with ``noun`` in the singular or plural, for messages."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def standing_seconds(alarm: Alarm, as_of: datetime) -> float:
    """Return how long the alarm stood in the alarm state up to ``as_of``.

    A cleared alarm stood until it cleared. An alarm that has not cleared is
    still standing, so it is measured up to the time of the analysis.
    """
    end = alarm.cleared_time if alarm.cleared_time is not None else as_of
    return max(0.0, (end - alarm.start_time).total_seconds())


def is_chattering(alarm: Alarm) -> bool:
    """Return True when the alarm returned to normal almost as soon as it rang.

    An occurrence that short gives the operator nothing to act on; a run of
    them is the signature of a missing deadband or delay timer.
    """
    duration = alarm.duration_seconds
    return duration is not None and duration < CHATTER_MAX_DURATION_SECONDS


def is_stale(alarm: Alarm, as_of: datetime, threshold: timedelta) -> bool:
    """Return True when the alarm stood for at least ``threshold``."""
    return standing_seconds(alarm, as_of) >= threshold.total_seconds()


def signature(alarm: Alarm) -> tuple[str, str]:
    """Return the identity of the configured alarm behind an occurrence."""
    return (alarm.asset_id, alarm.alarm_name)
