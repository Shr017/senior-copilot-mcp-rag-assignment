"""Tests for grouped alarm KPIs."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from alarm_simulator.analytics.summary import GroupDimension, SummaryKpi, summarize_alarms
from alarm_simulator.domain import Alarm, Severity

ALL_KPIS = tuple(SummaryKpi)


@pytest.fixture
def alarms(make_alarm: Callable[..., Alarm]) -> list[Alarm]:
    return [
        make_alarm(0, name="A", asset_id="X", severity=Severity.HIGH, ack=100, clear=600),
        make_alarm(1000, name="A", asset_id="X", severity=Severity.CRITICAL, ack=300, clear=30),
        make_alarm(2000, name="B", asset_id="X"),
        make_alarm(3000, name="A", asset_id="Y", severity=Severity.HIGH, ack=200, clear=20_000),
    ]


def test_summarize_alarms_computes_every_total(alarms: list[Alarm], t0: datetime) -> None:
    as_of = t0 + timedelta(seconds=4000)

    summary = summarize_alarms(alarms, group_by=(), kpis=ALL_KPIS, as_of=as_of)

    assert summary.totals == {
        "alarm_count": 4,
        "recurring_rate": 25.0,
        "avg_ack_delay": 200.0,
        "critical_count": 1,
        "suppression_candidate_rate": 50.0,
        "active_count": 1,
        "avg_duration": 6876.67,
    }
    assert summary.groups == ()


def test_summarize_alarms_groups_and_sorts_by_count(alarms: list[Alarm], t0: datetime) -> None:
    summary = summarize_alarms(
        alarms,
        group_by=(GroupDimension.ALARM_NAME,),
        kpis=(SummaryKpi.ALARM_COUNT, SummaryKpi.RECURRING_RATE),
        as_of=t0 + timedelta(seconds=4000),
    )

    assert [(group.key, group.kpis) for group in summary.groups] == [
        ({"alarm_name": "A"}, {"alarm_count": 3, "recurring_rate": 33.33}),
        ({"alarm_name": "B"}, {"alarm_count": 1, "recurring_rate": 0.0}),
    ]


def test_summarize_alarms_groups_by_several_dimensions(alarms: list[Alarm], t0: datetime) -> None:
    summary = summarize_alarms(
        alarms,
        group_by=(GroupDimension.ASSET_ID, GroupDimension.SEVERITY),
        kpis=(SummaryKpi.ALARM_COUNT,),
        as_of=t0,
    )

    assert [group.key for group in summary.groups] == [
        {"asset_id": "X", "severity": "critical"},
        {"asset_id": "X", "severity": "high"},
        {"asset_id": "X", "severity": "medium"},
        {"asset_id": "Y", "severity": "high"},
    ]


def test_summarize_alarms_handles_no_alarms(t0: datetime) -> None:
    summary = summarize_alarms([], group_by=(), kpis=ALL_KPIS, as_of=t0)

    assert summary.totals["alarm_count"] == 0
    assert summary.totals["recurring_rate"] == 0.0
    assert summary.totals["avg_ack_delay"] is None
    assert summary.totals["avg_duration"] is None
