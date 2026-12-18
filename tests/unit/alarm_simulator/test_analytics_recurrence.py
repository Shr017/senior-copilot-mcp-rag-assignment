"""Tests for the recurrence helpers."""

from collections.abc import Callable
from datetime import timedelta

from alarm_simulator.analytics.recurrence import count_earlier_occurrences, previous_occurrence
from alarm_simulator.domain import Alarm

DAY = 86_400


def test_count_earlier_occurrences_counts_only_the_look_back_window(
    make_alarm: Callable[..., Alarm],
) -> None:
    occurrences = [make_alarm(offset * DAY) for offset in (0, 20, 39, 40, 45)]
    subject = occurrences[3]

    count = count_earlier_occurrences(occurrences, subject, timedelta(days=30))

    assert count == 2


def test_count_earlier_occurrences_is_zero_for_the_first_occurrence(
    make_alarm: Callable[..., Alarm],
) -> None:
    occurrences = [make_alarm(0), make_alarm(DAY)]

    assert count_earlier_occurrences(occurrences, occurrences[0], timedelta(days=30)) == 0


def test_previous_occurrence_returns_the_immediately_preceding_one(
    make_alarm: Callable[..., Alarm],
) -> None:
    occurrences = [make_alarm(0), make_alarm(DAY), make_alarm(2 * DAY)]

    assert previous_occurrence(occurrences, occurrences[2]) is occurrences[1]
    assert previous_occurrence(occurrences, occurrences[0]) is None
