"""Alarm flood detection with a rolling window.

A flood is a period in which alarms arrive faster than an operator can deal
with them. Here a rolling window qualifies when it holds at least the
threshold number of alarm starts, and a flood is the union of overlapping
qualifying windows.
"""

from bisect import bisect_left
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from alarm_simulator.analytics.common import PERCENT
from alarm_simulator.domain import Alarm

TOP_CONTRIBUTORS: Final = 5
_PERCENT_DECIMALS: Final = 3


@dataclass(frozen=True, slots=True)
class AlarmContribution:
    """How many times one alarm of one asset rang during a flood."""

    alarm_name: str
    asset_name: str
    count: int


@dataclass(frozen=True, slots=True)
class AssetContribution:
    """How many alarms one asset raised during a flood."""

    asset_id: str
    asset_name: str
    count: int


@dataclass(frozen=True, slots=True)
class FloodWindow:
    """One flood: alarms that started in ``[start, end)``.

    ``peak_count_in_window`` is the largest number of alarms that any single
    rolling window inside the flood contained.
    """

    start: datetime
    end: datetime
    alarm_count: int
    peak_count_in_window: int
    top_alarms: tuple[AlarmContribution, ...]
    top_assets: tuple[AssetContribution, ...]


@dataclass(frozen=True, slots=True)
class FloodAnalysis:
    """Every flood in the analysed range, largest first, with overall totals."""

    flood_windows: tuple[FloodWindow, ...]
    total_flood_windows: int
    total_alarms_in_floods: int
    percent_time_in_flood: float


@dataclass(slots=True)
class _Span:
    """A flood under construction: a time span and the peak rolling count."""

    start: datetime
    end: datetime
    peak: int


def _qualifying_spans(
    starts: Sequence[datetime], threshold_count: int, rolling_window: timedelta
) -> list[_Span]:
    """Merge the rolling windows that reach the threshold into flood spans.

    Only windows that begin at an alarm need checking: any window can be slid
    forward to the next alarm without losing an alarm it contains.
    """
    spans: list[_Span] = []
    for index, window_start in enumerate(starts):
        window_end = window_start + rolling_window
        count = bisect_left(starts, window_end) - index
        if count < threshold_count:
            continue
        if spans and window_start <= spans[-1].end:
            spans[-1].end = window_end
            spans[-1].peak = max(spans[-1].peak, count)
        else:
            spans.append(_Span(window_start, window_end, count))
    return spans


def _top_alarms(alarms: Sequence[Alarm]) -> tuple[AlarmContribution, ...]:
    counts = Counter((alarm.alarm_name, alarm.asset_name) for alarm in alarms)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return tuple(
        AlarmContribution(alarm_name, asset_name, count)
        for (alarm_name, asset_name), count in ranked[:TOP_CONTRIBUTORS]
    )


def _top_assets(alarms: Sequence[Alarm]) -> tuple[AssetContribution, ...]:
    counts = Counter((alarm.asset_id, alarm.asset_name) for alarm in alarms)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return tuple(
        AssetContribution(asset_id, asset_name, count)
        for (asset_id, asset_name), count in ranked[:TOP_CONTRIBUTORS]
    )


def analyze_floods(
    alarms: Sequence[Alarm],
    *,
    start: datetime,
    end: datetime,
    threshold_count: int,
    rolling_window: timedelta,
) -> FloodAnalysis:
    """Find the floods among ``alarms`` within ``[start, end)``.

    Args:
        alarms: The alarms of one operating area, already filtered.
        start: Start of the analysed range.
        end: End of the analysed range; a flood never extends beyond it.
        threshold_count: Alarm starts in one rolling window that make a flood.
        rolling_window: Length of the rolling window.

    Returns:
        The floods ordered by descending alarm count, then by start time.
    """
    ordered = sorted(
        (alarm for alarm in alarms if start <= alarm.start_time < end),
        key=lambda alarm: (alarm.start_time, alarm.alarm_id),
    )
    starts = [alarm.start_time for alarm in ordered]
    windows: list[FloodWindow] = []
    for span in _qualifying_spans(starts, threshold_count, rolling_window):
        flood_end = min(span.end, end)
        members = ordered[bisect_left(starts, span.start) : bisect_left(starts, flood_end)]
        windows.append(
            FloodWindow(
                start=span.start,
                end=flood_end,
                alarm_count=len(members),
                peak_count_in_window=span.peak,
                top_alarms=_top_alarms(members),
                top_assets=_top_assets(members),
            )
        )
    flood_seconds = sum((window.end - window.start).total_seconds() for window in windows)
    windows.sort(key=lambda window: (-window.alarm_count, window.start))
    return FloodAnalysis(
        flood_windows=tuple(windows),
        total_flood_windows=len(windows),
        total_alarms_in_floods=sum(window.alarm_count for window in windows),
        percent_time_in_flood=round(
            PERCENT * flood_seconds / (end - start).total_seconds(), _PERCENT_DECIMALS
        ),
    )
