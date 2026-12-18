"""Tests for the search for alarms worth rationalizing."""

from collections.abc import Callable
from datetime import datetime, timedelta

from alarm_simulator.analytics.rationalization import Reason, find_rationalization_candidates
from alarm_simulator.domain import Alarm

STALE = timedelta(minutes=180)


def test_find_rationalization_candidates_classifies_and_scores(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    chatter = [
        make_alarm(offset, name="Chatter", asset_id="X", clear=20) for offset in (0, 60, 120, 180)
    ]
    stuck = [make_alarm(0, name="Stuck", asset_id="Y")]
    normal = [
        make_alarm(offset, name="Normal", asset_id="Z", ack=30, clear=600) for offset in (0, 900)
    ]

    candidates = find_rationalization_candidates(
        chatter + stuck + normal,
        as_of=t0 + timedelta(hours=5),
        recurrence_threshold=3,
        stale_threshold=STALE,
    )

    assert [candidate.alarm_name for candidate in candidates] == ["Chatter", "Stuck"]
    first, second = candidates
    assert first.reasons == (Reason.RECURRING, Reason.CHATTERING)
    assert (first.occurrence_count, first.chattering_count, first.stale_count) == (4, 4, 0)
    assert first.avg_duration_seconds == 20.0
    assert first.avg_ack_delay_seconds is None
    assert first.score == 48.33
    assert second.reasons == (Reason.STALE,)
    assert (second.occurrence_count, second.chattering_count, second.stale_count) == (1, 0, 1)
    assert second.score == 28.33


def test_find_rationalization_candidates_counts_long_cleared_alarms_as_stale(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0, ack=60, clear=4 * 3600)]

    candidates = find_rationalization_candidates(
        alarms, as_of=t0 + timedelta(days=1), recurrence_threshold=5, stale_threshold=STALE
    )

    assert candidates[0].reasons == (Reason.STALE,)
    assert candidates[0].avg_ack_delay_seconds == 60.0


def test_find_rationalization_candidates_flags_recurrence_at_the_threshold(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(offset * 3600, ack=30, clear=600) for offset in range(5)]

    candidates = find_rationalization_candidates(
        alarms, as_of=t0 + timedelta(days=1), recurrence_threshold=5, stale_threshold=STALE
    )

    assert candidates[0].reasons == (Reason.RECURRING,)
    assert candidates[0].score == 10.0
    assert "root cause" in candidates[0].suggested_action


def test_find_rationalization_candidates_suggests_an_action_for_each_reason(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(offset, clear=10) for offset in (0, 30, 60)]
    alarms.append(make_alarm(90))

    candidates = find_rationalization_candidates(
        alarms, as_of=t0 + timedelta(hours=4), recurrence_threshold=10, stale_threshold=STALE
    )

    assert candidates[0].reasons == (Reason.STALE, Reason.CHATTERING)
    assert "deadband" in candidates[0].suggested_action
    assert "instrument" in candidates[0].suggested_action


def test_find_rationalization_candidates_returns_nothing_for_healthy_alarms(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(0, ack=30, clear=600)]

    candidates = find_rationalization_candidates(
        alarms, as_of=t0 + timedelta(days=1), recurrence_threshold=5, stale_threshold=STALE
    )

    assert candidates == ()
