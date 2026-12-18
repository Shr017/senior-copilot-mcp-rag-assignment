"""Search for alarms that are candidates for rationalization.

An alarm is worth reviewing when it recurs often, when it stands for a long
time without anyone being able to clear it, or when it chatters. Each of those
is a sign that the alarm is not doing its job of prompting a useful operator
action.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from alarm_simulator.analytics.common import is_chattering, is_stale, mean, signature
from alarm_simulator.domain import Alarm, AlarmType, Severity

CHATTER_MIN_OCCURRENCES: Final = 3
RECURRENCE_SATURATION_FACTOR: Final = 4
RECURRENCE_POINTS: Final = 40.0
CHATTERING_POINTS: Final = 35.0
STALE_POINTS: Final = 25.0
_SCORE_DECIMALS: Final = 2


class Reason(StrEnum):
    """Why an alarm was put forward for rationalization."""

    RECURRING = "recurring"
    STALE = "stale"
    CHATTERING = "chattering"


SUGGESTED_ACTIONS: Final[Mapping[Reason, str]] = {
    Reason.RECURRING: (
        "Investigate the root cause of the recurrence and review the setpoint "
        "against the normal operating range."
    ),
    Reason.STALE: (
        "Repair the instrument or the standing condition; until then shelve the "
        "alarm under an authorised permit so it does not mask new alarms."
    ),
    Reason.CHATTERING: (
        "Add an on-delay or widen the deadband so that brief excursions do not "
        "annunciate, and check the sensor for noise or a loose connection."
    ),
}


@dataclass(frozen=True, slots=True)
class RationalizationCandidate:
    """One configured alarm, why it should be reviewed, and how urgently.

    ``score`` runs from 0 to 100. Recurrence contributes up to 40 points,
    reaching the maximum at four times the recurrence threshold. The share of
    occurrences that chattered contributes up to 35 points and the share that
    went stale up to 25.
    """

    asset_id: str
    asset_name: str
    alarm_name: str
    alarm_type: AlarmType
    severity: Severity
    occurrence_count: int
    chattering_count: int
    stale_count: int
    avg_ack_delay_seconds: float | None
    avg_duration_seconds: float | None
    reasons: tuple[Reason, ...]
    suggested_action: str
    score: float


def _score(occurrences: int, chattering: int, stale: int, recurrence_threshold: int) -> float:
    saturation = recurrence_threshold * RECURRENCE_SATURATION_FACTOR
    recurrence_share = min(1.0, occurrences / saturation)
    return round(
        RECURRENCE_POINTS * recurrence_share
        + CHATTERING_POINTS * chattering / occurrences
        + STALE_POINTS * stale / occurrences,
        _SCORE_DECIMALS,
    )


def _assess(
    occurrences: Sequence[Alarm],
    as_of: datetime,
    recurrence_threshold: int,
    stale_threshold: timedelta,
) -> RationalizationCandidate | None:
    chattering = sum(1 for alarm in occurrences if is_chattering(alarm))
    stale = sum(1 for alarm in occurrences if is_stale(alarm, as_of, stale_threshold))
    reasons: list[Reason] = []
    if len(occurrences) >= recurrence_threshold:
        reasons.append(Reason.RECURRING)
    if stale > 0:
        reasons.append(Reason.STALE)
    if chattering >= CHATTER_MIN_OCCURRENCES:
        reasons.append(Reason.CHATTERING)
    if not reasons:
        return None
    first = occurrences[0]
    return RationalizationCandidate(
        asset_id=first.asset_id,
        asset_name=first.asset_name,
        alarm_name=first.alarm_name,
        alarm_type=first.alarm_type,
        severity=first.severity,
        occurrence_count=len(occurrences),
        chattering_count=chattering,
        stale_count=stale,
        avg_ack_delay_seconds=mean(
            alarm.ack_delay_seconds for alarm in occurrences if alarm.ack_delay_seconds is not None
        ),
        avg_duration_seconds=mean(
            alarm.duration_seconds for alarm in occurrences if alarm.duration_seconds is not None
        ),
        reasons=tuple(reasons),
        suggested_action=" ".join(SUGGESTED_ACTIONS[reason] for reason in reasons),
        score=_score(len(occurrences), chattering, stale, recurrence_threshold),
    )


def find_rationalization_candidates(
    alarms: Sequence[Alarm],
    *,
    as_of: datetime,
    recurrence_threshold: int,
    stale_threshold: timedelta,
) -> tuple[RationalizationCandidate, ...]:
    """Return the alarms that recur, go stale or chatter, most pressing first.

    Args:
        alarms: The alarms to examine, already filtered by the caller.
        as_of: The time of the analysis, used to measure alarms still standing.
        recurrence_threshold: Occurrences from which an alarm counts as recurring.
        stale_threshold: Standing time from which an occurrence counts as stale.
    """
    occurrences: defaultdict[tuple[str, str], list[Alarm]] = defaultdict(list)
    for alarm in alarms:
        occurrences[signature(alarm)].append(alarm)
    candidates = [
        candidate
        for group in occurrences.values()
        if (candidate := _assess(group, as_of, recurrence_threshold, stale_threshold)) is not None
    ]
    candidates.sort(
        key=lambda candidate: (-candidate.score, candidate.asset_id, candidate.alarm_name)
    )
    return tuple(candidates)
