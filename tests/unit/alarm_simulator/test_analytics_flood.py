"""Tests for alarm flood detection."""

from collections.abc import Callable
from datetime import datetime, timedelta

from alarm_simulator.analytics.flood import analyze_floods
from alarm_simulator.domain import Alarm

WINDOW = timedelta(minutes=10)


def test_analyze_floods_finds_the_union_of_qualifying_rolling_windows(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    burst = [make_alarm(offset, name="Trip") for offset in (0, 60, 120)]
    burst += [make_alarm(offset, name="Low Flow", asset_id="AST-2") for offset in (180, 240, 300)]
    alarms = [*burst, make_alarm(3000)]

    analysis = analyze_floods(
        alarms, start=t0, end=t0 + timedelta(seconds=6600), threshold_count=5, rolling_window=WINDOW
    )

    assert analysis.total_flood_windows == 1
    window = analysis.flood_windows[0]
    assert window.start == t0
    assert window.end == t0 + timedelta(seconds=660)
    assert window.alarm_count == 6
    assert window.peak_count_in_window == 6
    assert analysis.total_alarms_in_floods == 6
    assert analysis.percent_time_in_flood == 10.0


def test_analyze_floods_ranks_the_contributing_alarms_and_assets(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(offset, name="Trip", asset_name="Boiler") for offset in (0, 10, 20, 30)]
    alarms += [make_alarm(40, name="Low Flow", asset_id="AST-2", asset_name="Fan")]

    analysis = analyze_floods(
        alarms, start=t0, end=t0 + timedelta(hours=1), threshold_count=5, rolling_window=WINDOW
    )

    window = analysis.flood_windows[0]
    assert [(top.alarm_name, top.asset_name, top.count) for top in window.top_alarms] == [
        ("Trip", "Boiler", 4),
        ("Low Flow", "Fan", 1),
    ]
    assert [(top.asset_id, top.count) for top in window.top_assets] == [("AST-1", 4), ("AST-2", 1)]


def test_analyze_floods_returns_the_largest_flood_first(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    small = [make_alarm(offset) for offset in range(0, 50, 10)]
    large = [make_alarm(7200 + offset) for offset in range(0, 80, 10)]

    analysis = analyze_floods(
        small + large,
        start=t0,
        end=t0 + timedelta(hours=4),
        threshold_count=5,
        rolling_window=WINDOW,
    )

    assert [window.alarm_count for window in analysis.flood_windows] == [8, 5]
    assert analysis.total_alarms_in_floods == 13


def test_analyze_floods_merges_overlapping_windows_and_clamps_to_the_range(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(offset) for offset in range(0, 1200, 100)]
    end = t0 + timedelta(seconds=1200)

    analysis = analyze_floods(alarms, start=t0, end=end, threshold_count=5, rolling_window=WINDOW)

    assert analysis.total_flood_windows == 1
    assert analysis.flood_windows[0].start == t0
    assert analysis.flood_windows[0].end == end
    assert analysis.flood_windows[0].alarm_count == 12
    assert analysis.flood_windows[0].peak_count_in_window == 6


def test_analyze_floods_reports_nothing_below_the_threshold(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarms = [make_alarm(offset) for offset in (0, 60, 120, 180)]

    analysis = analyze_floods(
        alarms, start=t0, end=t0 + timedelta(hours=1), threshold_count=5, rolling_window=WINDOW
    )

    assert analysis.flood_windows == ()
    assert analysis.total_flood_windows == 0
    assert analysis.percent_time_in_flood == 0.0
