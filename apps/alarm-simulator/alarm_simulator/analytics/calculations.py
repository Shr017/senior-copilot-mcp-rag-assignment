"""The built-in KPI calculations behind the calculation endpoints.

A client chooses a calculation by name. The name selects one of the functions
in this module; nothing a client sends is ever evaluated as code.
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from alarm_simulator.analytics import calculation_code
from alarm_simulator.analytics.common import (
    ACK_TARGET_SECONDS,
    DEFAULT_STALE_THRESHOLD,
    RATIO_DECIMALS,
    counted,
    is_chattering,
    is_stale,
    percentage,
)
from alarm_simulator.analytics.flood import analyze_floods
from alarm_simulator.domain import SEVERITY_ORDER, Alarm, Severity
from opskit.timeutil import to_iso

FLOOD_THRESHOLD_COUNT: Final = 10
FLOOD_ROLLING_WINDOW: Final = timedelta(minutes=10)
FLOOD_TIME_TARGET_PERCENT: Final = 1.0
RESPONSE_EFFICIENCY_TARGET_PERCENT: Final = 90.0
RESPONSE_EFFICIENCY_REVIEW_PERCENT: Final = 80.0
SECONDS_PER_DAY: Final = 86_400
BREAKDOWN_LIMIT: Final = 10

PERCENT_UNIT: Final = "percent"
DENSITY_UNIT: Final = "critical alarms per day"


class CalculationType(StrEnum):
    """Names of the calculations a client can ask for."""

    ALARM_FLOOD_INDEX = "alarm_flood_index"
    CRITICAL_ALARM_DENSITY = "critical_alarm_density"
    OPERATOR_RESPONSE_EFFICIENCY = "operator_response_efficiency"
    NUISANCE_ALARM_SCORE = "nuisance_alarm_score"


@dataclass(frozen=True, slots=True)
class BreakdownItem:
    """One labelled component of a calculation result."""

    key: str
    value: float


@dataclass(frozen=True, slots=True)
class CalculationOutcome:
    """The result of one calculation.

    ``value`` is ``None`` when the KPI is undefined for the selection, for
    example a response efficiency with no alarm to respond to. ``target`` and
    ``meets_target`` are ``None`` for KPIs that have no agreed target.
    """

    value: float | None
    unit: str
    interpretation: str
    target: float | None
    meets_target: bool | None
    breakdown: tuple[BreakdownItem, ...]
    inputs_used: Mapping[str, int | float]


@dataclass(frozen=True, slots=True)
class _Period:
    """The time range of a calculation and the time it is evaluated at."""

    start: datetime
    end: datetime
    as_of: datetime


def _alarm_flood_index(alarms: Sequence[Alarm], period: _Period) -> CalculationOutcome:
    analysis = analyze_floods(
        alarms,
        start=period.start,
        end=period.end,
        threshold_count=FLOOD_THRESHOLD_COUNT,
        rolling_window=FLOOD_ROLLING_WINDOW,
    )
    value = round(analysis.percent_time_in_flood, RATIO_DECIMALS)
    meets_target = value <= FLOOD_TIME_TARGET_PERCENT
    verdict = "within" if meets_target else "above"
    return CalculationOutcome(
        value=value,
        unit=PERCENT_UNIT,
        interpretation=(
            f"{counted(analysis.total_flood_windows, 'flood window')} held "
            f"{counted(analysis.total_alarms_in_floods, 'alarm')}; time in flood is {verdict} "
            f"the {FLOOD_TIME_TARGET_PERCENT:g} percent target."
        ),
        target=FLOOD_TIME_TARGET_PERCENT,
        meets_target=meets_target,
        breakdown=tuple(
            BreakdownItem(to_iso(window.start), float(window.alarm_count))
            for window in analysis.flood_windows[:BREAKDOWN_LIMIT]
        ),
        inputs_used={
            "alarms_in_scope": len(alarms),
            "flood_windows": analysis.total_flood_windows,
            "alarms_in_floods": analysis.total_alarms_in_floods,
        },
    )


def _critical_alarm_density(alarms: Sequence[Alarm], period: _Period) -> CalculationOutcome:
    critical = [alarm for alarm in alarms if alarm.severity is Severity.CRITICAL]
    days = round((period.end - period.start).total_seconds() / SECONDS_PER_DAY, RATIO_DECIMALS)
    density = round(len(critical) / days, RATIO_DECIMALS)
    by_asset = Counter(alarm.asset_id for alarm in critical)
    ranked = sorted(by_asset.items(), key=lambda item: (-item[1], item[0]))
    interpretation = f"{counted(len(critical), 'critical alarm')}, {density:g} per day on average."
    if ranked:
        top_asset, top_count = ranked[0]
        interpretation += f" {top_asset} raised the most, {top_count}."
    return CalculationOutcome(
        value=density,
        unit=DENSITY_UNIT,
        interpretation=interpretation,
        target=None,
        meets_target=None,
        breakdown=tuple(
            BreakdownItem(asset_id, float(count)) for asset_id, count in ranked[:BREAKDOWN_LIMIT]
        ),
        inputs_used={
            "alarms_in_scope": len(alarms),
            "critical_alarms": len(critical),
            "days": days,
        },
    )


def _response_met_target(alarm: Alarm, as_of: datetime) -> bool | None:
    """Judge the operator response to one alarm.

    Returns ``None`` when there is nothing to judge: the alarm cleared by
    itself before anyone acknowledged it, or it is unacknowledged but has not
    yet been waiting longer than its target.
    """
    target = ACK_TARGET_SECONDS[alarm.severity]
    if alarm.ack_delay_seconds is not None:
        return alarm.ack_delay_seconds <= target
    if alarm.cleared_time is not None:
        return None
    waiting = (as_of - alarm.start_time).total_seconds()
    return False if waiting > target else None


def _efficiency_verdict(value: float) -> str:
    if value >= RESPONSE_EFFICIENCY_TARGET_PERCENT:
        return f"meets the {RESPONSE_EFFICIENCY_TARGET_PERCENT:g} percent target"
    if value >= RESPONSE_EFFICIENCY_REVIEW_PERCENT:
        return f"is below the {RESPONSE_EFFICIENCY_TARGET_PERCENT:g} percent target"
    return (
        f"is below {RESPONSE_EFFICIENCY_REVIEW_PERCENT:g} percent and needs shift supervisor review"
    )


def _operator_response_efficiency(alarms: Sequence[Alarm], period: _Period) -> CalculationOutcome:
    judged: dict[Severity, list[bool]] = {severity: [] for severity in reversed(SEVERITY_ORDER)}
    cleared_unacknowledged = 0
    for alarm in alarms:
        met = _response_met_target(alarm, period.as_of)
        if met is not None:
            judged[alarm.severity].append(met)
        elif alarm.cleared_time is not None:
            cleared_unacknowledged += 1
    evaluated = sum(len(results) for results in judged.values())
    within_target = sum(sum(results) for results in judged.values())
    value = percentage(within_target, evaluated) if evaluated else None
    if value is None:
        interpretation = "No alarm in the selection required an operator response."
    else:
        interpretation = (
            f"{within_target} of {evaluated} alarms were acknowledged within the target "
            f"for their severity; the efficiency {_efficiency_verdict(value)}."
        )
    return CalculationOutcome(
        value=value,
        unit=PERCENT_UNIT,
        interpretation=interpretation,
        target=RESPONSE_EFFICIENCY_TARGET_PERCENT,
        meets_target=None if value is None else value >= RESPONSE_EFFICIENCY_TARGET_PERCENT,
        breakdown=tuple(
            BreakdownItem(severity.value, percentage(sum(results), len(results)))
            for severity, results in judged.items()
            if results
        ),
        inputs_used={
            "alarms_in_scope": len(alarms),
            "alarms_evaluated": evaluated,
            "acknowledged_within_target": within_target,
            "cleared_without_acknowledgement": cleared_unacknowledged,
        },
    )


def _nuisance_alarm_score(alarms: Sequence[Alarm], period: _Period) -> CalculationOutcome:
    chattering = [alarm for alarm in alarms if is_chattering(alarm)]
    stale = [
        alarm
        for alarm in alarms
        if not is_chattering(alarm) and is_stale(alarm, period.as_of, DEFAULT_STALE_THRESHOLD)
    ]
    nuisance = chattering + stale
    by_alarm = Counter(f"{alarm.tag} {alarm.alarm_name}" for alarm in nuisance)
    ranked = sorted(by_alarm.items(), key=lambda item: (-item[1], item[0]))
    value = percentage(len(nuisance), len(alarms)) if alarms else None
    if not alarms:
        interpretation = "No alarms in the selection."
    elif not ranked:
        interpretation = "No chattering or stale alarm occurrences in the selection."
    else:
        top_alarm, top_count = ranked[0]
        interpretation = (
            f"{len(nuisance)} of {len(alarms)} occurrences were chattering or stale; "
            f"{top_alarm} accounts for {top_count} of them."
        )
    return CalculationOutcome(
        value=value,
        unit=PERCENT_UNIT,
        interpretation=interpretation,
        target=None,
        meets_target=None,
        breakdown=tuple(
            BreakdownItem(alarm, float(count)) for alarm, count in ranked[:BREAKDOWN_LIMIT]
        ),
        inputs_used={
            "alarms_in_scope": len(alarms),
            "chattering_occurrences": len(chattering),
            "stale_occurrences": len(stale),
        },
    )


@dataclass(frozen=True, slots=True)
class CalculationSpec:
    """Everything known about one calculation: how to describe it and run it."""

    description: str
    output_unit: str
    code: str
    compute: Callable[[Sequence[Alarm], _Period], CalculationOutcome]


CALCULATIONS: Final[Mapping[CalculationType, CalculationSpec]] = {
    CalculationType.ALARM_FLOOD_INDEX: CalculationSpec(
        description=(
            "Percentage of the period spent in alarm flood, where a flood is "
            f"{FLOOD_THRESHOLD_COUNT} or more alarms within a rolling "
            f"{FLOOD_ROLLING_WINDOW.seconds // 60} minute window."
        ),
        output_unit=PERCENT_UNIT,
        code=calculation_code.ALARM_FLOOD_INDEX_CODE,
        compute=_alarm_flood_index,
    ),
    CalculationType.CRITICAL_ALARM_DENSITY: CalculationSpec(
        description="Critical-severity alarms per day over the period.",
        output_unit=DENSITY_UNIT,
        code=calculation_code.CRITICAL_ALARM_DENSITY_CODE,
        compute=_critical_alarm_density,
    ),
    CalculationType.OPERATOR_RESPONSE_EFFICIENCY: CalculationSpec(
        description=(
            "Percentage of alarms acknowledged within the target for their severity: "
            "critical 120 s, high 300 s, medium 600 s, low 1800 s. Alarms that cleared "
            "before anyone acknowledged them are not judged."
        ),
        output_unit=PERCENT_UNIT,
        code=calculation_code.OPERATOR_RESPONSE_EFFICIENCY_CODE,
        compute=_operator_response_efficiency,
    ),
    CalculationType.NUISANCE_ALARM_SCORE: CalculationSpec(
        description=(
            "Percentage of alarm occurrences that were chattering (cleared in under "
            "60 s) or stale (standing for 180 minutes or more)."
        ),
        output_unit=PERCENT_UNIT,
        code=calculation_code.NUISANCE_ALARM_SCORE_CODE,
        compute=_nuisance_alarm_score,
    ),
}


def run_calculation(
    calculation_type: CalculationType,
    alarms: Sequence[Alarm],
    *,
    start: datetime,
    end: datetime,
    as_of: datetime,
) -> CalculationOutcome:
    """Run the named built-in calculation over ``alarms``.

    Args:
        calculation_type: Which calculation to run.
        alarms: The alarms in scope, already filtered by the caller.
        start: Start of the period the alarms were selected from.
        end: End of that period.
        as_of: The time of the analysis, used for alarms that are still
            standing or still waiting for acknowledgement.
    """
    return CALCULATIONS[calculation_type].compute(alarms, _Period(start, end, as_of))
