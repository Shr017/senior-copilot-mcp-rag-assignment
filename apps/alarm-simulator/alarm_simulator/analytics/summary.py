"""Grouped alarm KPIs: counts, rates and averages for a set of alarms."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from alarm_simulator.analytics.common import (
    DEFAULT_STALE_THRESHOLD,
    is_chattering,
    is_stale,
    mean,
    percentage,
    signature,
)
from alarm_simulator.domain import Alarm, AlarmStatus, Severity

type KpiValue = int | float | None


class GroupDimension(StrEnum):
    """Alarm attributes that a summary can be grouped by."""

    ALARM_NAME = "alarm_name"
    ASSET_ID = "asset_id"
    ASSET_NAME = "asset_name"
    SEVERITY = "severity"
    ALARM_TYPE = "alarm_type"
    SITE = "site"
    UNIT = "unit"
    STATUS = "status"


class SummaryKpi(StrEnum):
    """KPIs that a summary can report."""

    ALARM_COUNT = "alarm_count"
    RECURRING_RATE = "recurring_rate"
    AVG_ACK_DELAY = "avg_ack_delay"
    CRITICAL_COUNT = "critical_count"
    SUPPRESSION_CANDIDATE_RATE = "suppression_candidate_rate"
    ACTIVE_COUNT = "active_count"
    AVG_DURATION = "avg_duration"


@dataclass(frozen=True, slots=True)
class SummaryGroup:
    """The KPIs of the alarms that share one combination of dimension values."""

    key: Mapping[str, str]
    kpis: Mapping[str, KpiValue]


@dataclass(frozen=True, slots=True)
class AlarmSummary:
    """KPIs for the whole selection and for each group within it."""

    totals: Mapping[str, KpiValue]
    groups: tuple[SummaryGroup, ...]


def _recurring_rate(alarms: Sequence[Alarm]) -> float:
    """Percentage of occurrences that repeat an alarm already seen in the set."""
    distinct = len({signature(alarm) for alarm in alarms})
    return percentage(len(alarms) - distinct, len(alarms))


def _suppression_candidate_rate(alarms: Sequence[Alarm], as_of: datetime) -> float:
    """Percentage of occurrences that were chattering or stale."""
    nuisance = sum(
        1
        for alarm in alarms
        if is_chattering(alarm) or is_stale(alarm, as_of, DEFAULT_STALE_THRESHOLD)
    )
    return percentage(nuisance, len(alarms))


def _kpi_value(kpi: SummaryKpi, alarms: Sequence[Alarm], as_of: datetime) -> KpiValue:
    match kpi:
        case SummaryKpi.ALARM_COUNT:
            return len(alarms)
        case SummaryKpi.RECURRING_RATE:
            return _recurring_rate(alarms)
        case SummaryKpi.AVG_ACK_DELAY:
            return mean(
                alarm.ack_delay_seconds for alarm in alarms if alarm.ack_delay_seconds is not None
            )
        case SummaryKpi.CRITICAL_COUNT:
            return sum(1 for alarm in alarms if alarm.severity is Severity.CRITICAL)
        case SummaryKpi.SUPPRESSION_CANDIDATE_RATE:
            return _suppression_candidate_rate(alarms, as_of)
        case SummaryKpi.ACTIVE_COUNT:
            return sum(1 for alarm in alarms if alarm.status is AlarmStatus.ACTIVE)
        case SummaryKpi.AVG_DURATION:
            return mean(
                alarm.duration_seconds for alarm in alarms if alarm.duration_seconds is not None
            )


def _compute_kpis(
    alarms: Sequence[Alarm], kpis: Sequence[SummaryKpi], as_of: datetime
) -> dict[str, KpiValue]:
    return {kpi.value: _kpi_value(kpi, alarms, as_of) for kpi in kpis}


def summarize_alarms(
    alarms: Sequence[Alarm],
    *,
    group_by: Sequence[GroupDimension],
    kpis: Sequence[SummaryKpi],
    as_of: datetime,
) -> AlarmSummary:
    """Compute the requested KPIs overall and per group.

    Args:
        alarms: The alarms to summarise, already filtered by the caller.
        group_by: Dimensions that define the groups; empty for totals only.
        kpis: The KPIs to compute.
        as_of: The time of the analysis, used to judge how long an alarm that
            has not cleared has been standing.

    Returns:
        Totals and groups. Groups are ordered by descending alarm count and
        then by key, so the order does not depend on the input order.
    """
    members: defaultdict[tuple[str, ...], list[Alarm]] = defaultdict(list)
    if group_by:
        for alarm in alarms:
            key = tuple(str(getattr(alarm, dimension.value)) for dimension in group_by)
            members[key].append(alarm)
    ordered = sorted(members.items(), key=lambda item: (-len(item[1]), item[0]))
    groups = tuple(
        SummaryGroup(
            key={dimension.value: value for dimension, value in zip(group_by, key, strict=True)},
            kpis=_compute_kpis(group_alarms, kpis, as_of),
        )
        for key, group_alarms in ordered
    )
    return AlarmSummary(totals=_compute_kpis(alarms, kpis, as_of), groups=groups)
