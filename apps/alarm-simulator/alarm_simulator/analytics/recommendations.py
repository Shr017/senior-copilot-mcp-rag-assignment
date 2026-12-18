"""Operator action recommendations for one alarm.

The steps come from the playbook for the alarm. They are then adjusted with
what the alarm history shows: a follow-up alarm that changes the diagnosis,
and a recurrence count that meets the escalation rule.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median
from typing import Final

from alarm_simulator.analytics.playbooks import find_playbook
from alarm_simulator.analytics.playbooks.model import (
    Cause,
    FollowUpRule,
    PlaybookStep,
    StepCategory,
)
from alarm_simulator.domain import Alarm, Asset, Severity

ESCALATION_SEVERITIES: Final = frozenset({Severity.HIGH, Severity.CRITICAL})
ESCALATION_COUNT_24H: Final = 3
ESCALATION_COUNT_30D: Final = 10
ESCALATION_ACTION: Final = "Escalate to the reliability engineer and raise a tracked issue."
ONE_DAY: Final = timedelta(hours=24)
THIRTY_DAYS: Final = timedelta(days=30)
HISTORY_WINDOW: Final = timedelta(days=90)
CO_ALARM_WINDOW: Final = timedelta(minutes=15)
RELATED_WINDOW: Final = timedelta(minutes=30)
DEFAULT_RELATED_LIMIT: Final = 10
SECONDS_PER_MINUTE: Final = 60

STANDBY_RELATIONSHIP: Final = "standby"
SUCTION_SOURCE_RELATIONSHIP: Final = "suction_source"
GENERIC_STANDBY: Final = "the standby unit"
GENERIC_SUCTION_SOURCE: Final = "the suction vessel"


@dataclass(frozen=True, slots=True)
class Recommendation:
    """One numbered step of the recommended response."""

    step: int
    action: str
    rationale: str
    category: StepCategory


@dataclass(frozen=True, slots=True)
class OperatorGuidance:
    """The recommended response to an alarm and its probable causes."""

    recommendations: tuple[Recommendation, ...]
    probable_causes: tuple[Cause, ...]


@dataclass(frozen=True, slots=True)
class HistoricalPattern:
    """How the same alarm on the same asset has behaved recently."""

    occurrences_last_90_days: int
    typical_time_to_clear_minutes: float | None
    most_common_co_alarm: str | None


def _placeholders(asset: Asset) -> dict[str, str]:
    """Map playbook placeholders to the tags of this asset and its neighbours."""
    related = {link.relationship: link.tag for link in asset.related_assets}
    return {
        "tag": asset.tag,
        "standby": related.get(STANDBY_RELATIONSHIP, GENERIC_STANDBY),
        "suction_source": related.get(SUCTION_SOURCE_RELATIONSHIP, GENERIC_SUCTION_SOURCE),
    }


def _minutes_until_follow_up(
    alarm: Alarm, rule: FollowUpRule, asset_alarms: Sequence[Alarm]
) -> float | None:
    """Return the delay to the first follow-up alarm inside the rule's window."""
    window = timedelta(minutes=rule.within_minutes)
    delays = [
        other.start_time - alarm.start_time
        for other in asset_alarms
        if other.alarm_name == rule.alarm_name
        and timedelta(0) < other.start_time - alarm.start_time <= window
    ]
    if not delays:
        return None
    return round(min(delays).total_seconds() / SECONDS_PER_MINUTE, 1)


def _apply_follow_up(
    steps: list[PlaybookStep], alarm: Alarm, rule: FollowUpRule, asset_alarms: Sequence[Alarm]
) -> None:
    minutes = _minutes_until_follow_up(alarm, rule, asset_alarms)
    if minutes is None:
        steps.append(PlaybookStep(StepCategory.IMMEDIATE, rule.action_to_watch, rule.rationale))
        return
    observed = (
        f"{rule.alarm_name} started {minutes:g} minutes after this alarm, inside the "
        f"{rule.within_minutes} minute window. {rule.rationale}"
    )
    steps.insert(0, PlaybookStep(StepCategory.IMMEDIATE, rule.action_when_seen, observed))


def _escalation_step(alarm: Alarm, asset_alarms: Sequence[Alarm]) -> PlaybookStep | None:
    """Return the escalation step when the recurrence rule is met.

    The rule: a high or critical alarm that has occurred three or more times
    in 24 hours, or ten or more times in 30 days, counting this occurrence.
    """
    if alarm.severity not in ESCALATION_SEVERITIES:
        return None
    starts = [
        other.start_time
        for other in asset_alarms
        if other.alarm_name == alarm.alarm_name and other.start_time <= alarm.start_time
    ]
    in_24_hours = sum(1 for start in starts if start > alarm.start_time - ONE_DAY)
    in_30_days = sum(1 for start in starts if start > alarm.start_time - THIRTY_DAYS)
    if in_24_hours < ESCALATION_COUNT_24H and in_30_days < ESCALATION_COUNT_30D:
        return None
    rationale = (
        f"{in_30_days} occurrences in 30 days and {in_24_hours} in 24 hours meet the "
        f"escalation rule of {ESCALATION_COUNT_24H} or more in 24 hours or "
        f"{ESCALATION_COUNT_30D} or more in 30 days."
    )
    return PlaybookStep(StepCategory.ESCALATION, ESCALATION_ACTION, rationale)


def recommend_actions(
    alarm: Alarm, asset: Asset, asset_alarms: Sequence[Alarm]
) -> OperatorGuidance:
    """Build the recommended operator response to ``alarm``.

    Args:
        alarm: The alarm to respond to.
        asset: The asset that raised it; its related assets fill the playbook
            placeholders.
        asset_alarms: Every alarm on the same asset, used to detect a
            follow-up alarm and to count recurrences.
    """
    playbook = find_playbook(alarm.alarm_name, alarm.alarm_type)
    steps = list(playbook.steps)
    if playbook.follow_up is not None:
        _apply_follow_up(steps, alarm, playbook.follow_up, asset_alarms)
    escalation = _escalation_step(alarm, asset_alarms)
    if escalation is not None:
        steps.append(escalation)
    placeholders = _placeholders(asset)
    recommendations = tuple(
        Recommendation(
            step=number,
            action=step.action.format_map(placeholders),
            rationale=step.rationale.format_map(placeholders),
            category=step.category,
        )
        for number, step in enumerate(steps, start=1)
    )
    return OperatorGuidance(recommendations=recommendations, probable_causes=playbook.causes)


def find_related_alarms(
    alarm: Alarm, candidates: Sequence[Alarm], limit: int = DEFAULT_RELATED_LIMIT
) -> tuple[Alarm, ...]:
    """Return alarms that started close in time to ``alarm``.

    ``candidates`` are the alarms of the asset and of the assets related to
    it. The nearest ``limit`` alarms are kept and returned in time order.
    """
    nearby = [
        other
        for other in candidates
        if other.alarm_id != alarm.alarm_id
        and abs(other.start_time - alarm.start_time) <= RELATED_WINDOW
    ]
    nearby.sort(key=lambda other: (abs(other.start_time - alarm.start_time), other.alarm_id))
    return tuple(sorted(nearby[:limit], key=lambda other: (other.start_time, other.alarm_id)))


def describe_history(
    alarm: Alarm, asset_alarms: Sequence[Alarm], as_of: datetime
) -> HistoricalPattern:
    """Summarise the last 90 days of the same alarm on the same asset.

    Args:
        alarm: The alarm whose history is wanted.
        asset_alarms: Every alarm on the same asset.
        as_of: The end of the 90-day window.
    """
    earliest = as_of - HISTORY_WINDOW
    occurrences = [
        other
        for other in asset_alarms
        if other.alarm_name == alarm.alarm_name and earliest <= other.start_time <= as_of
    ]
    durations = [
        other.duration_seconds for other in occurrences if other.duration_seconds is not None
    ]
    co_alarms = Counter(
        other.alarm_name
        for occurrence in occurrences
        for other in asset_alarms
        if other.alarm_name != alarm.alarm_name
        and abs(other.start_time - occurrence.start_time) <= CO_ALARM_WINDOW
    )
    ranked = sorted(co_alarms.items(), key=lambda item: (-item[1], item[0]))
    return HistoricalPattern(
        occurrences_last_90_days=len(occurrences),
        typical_time_to_clear_minutes=(
            round(median(durations) / SECONDS_PER_MINUTE, 1) if durations else None
        ),
        most_common_co_alarm=ranked[0][0] if ranked else None,
    )
