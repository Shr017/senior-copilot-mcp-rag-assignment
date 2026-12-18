"""Helpers that place one alarm occurrence in the history of the same alarm."""

from collections.abc import Sequence
from datetime import timedelta

from alarm_simulator.domain import Alarm


def count_earlier_occurrences(
    occurrences: Sequence[Alarm], alarm: Alarm, look_back: timedelta
) -> int:
    """Count occurrences that started within ``look_back`` before ``alarm`` did.

    ``occurrences`` are the occurrences of the same alarm on the same asset.
    The alarm itself is not counted.
    """
    earliest = alarm.start_time - look_back
    return sum(
        1
        for other in occurrences
        if other.alarm_id != alarm.alarm_id and earliest <= other.start_time < alarm.start_time
    )


def previous_occurrence(occurrences: Sequence[Alarm], alarm: Alarm) -> Alarm | None:
    """Return the occurrence that most recently preceded ``alarm``, if any."""
    earlier = [other for other in occurrences if other.start_time < alarm.start_time]
    return max(earlier, key=lambda other: other.start_time, default=None)
