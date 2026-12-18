"""Priority scoring: how urgently one alarm deserves the operator's attention.

The score is a weighted sum of five factors, each normalised to the range
0 to 1. Returning the factors with the score lets a reader see why an alarm
ranks where it does.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from alarm_simulator.analytics.common import ACK_TARGET_SECONDS, counted
from alarm_simulator.domain import Alarm, AlarmStatus, AlarmType, Criticality, Severity

MAX_SCORE: Final = 100.0
RECURRENCE_SATURATION: Final = 10
SECONDS_PER_MINUTE: Final = 60
_SCORE_DECIMALS: Final = 2

SEVERITY_WEIGHT: Final = 0.40
CRITICALITY_WEIGHT: Final = 0.25
RECURRENCE_WEIGHT: Final = 0.15
ALARM_TYPE_WEIGHT: Final = 0.10
ALARM_STATE_WEIGHT: Final = 0.10

SEVERITY_VALUE: Final[Mapping[Severity, float]] = {
    Severity.CRITICAL: 1.0,
    Severity.HIGH: 0.75,
    Severity.MEDIUM: 0.45,
    Severity.LOW: 0.2,
}
CRITICALITY_VALUE: Final[Mapping[Criticality, float]] = {
    Criticality.A: 1.0,
    Criticality.B: 0.6,
    Criticality.C: 0.3,
}
ALARM_TYPE_VALUE: Final[Mapping[AlarmType, float]] = {
    AlarmType.SAFETY: 1.0,
    AlarmType.PROCESS: 0.7,
    AlarmType.DEVICE: 0.6,
    AlarmType.SYSTEM: 0.3,
}
ALARM_STATE_VALUE: Final[Mapping[AlarmStatus, float]] = {
    AlarmStatus.ACTIVE: 1.0,
    AlarmStatus.ACKNOWLEDGED: 0.5,
    AlarmStatus.SHELVED: 0.2,
    AlarmStatus.CLEARED: 0.0,
}

# Lowest score of each band, highest band first, with the severity whose
# acknowledgement target sets the band's response time.
PRIORITY_BANDS: Final[tuple[tuple[str, float, Severity], ...]] = (
    ("P1", 75.0, Severity.CRITICAL),
    ("P2", 55.0, Severity.HIGH),
    ("P3", 35.0, Severity.MEDIUM),
    ("P4", 0.0, Severity.LOW),
)


@dataclass(frozen=True, slots=True)
class PriorityFactor:
    """One input to the score: ``contribution`` is ``weight * value * 100``."""

    name: str
    weight: float
    value: float
    contribution: float
    detail: str


@dataclass(frozen=True, slots=True)
class PriorityScore:
    """The priority of one alarm with the factors that produced it."""

    alarm_id: str
    asset_id: str
    asset_name: str
    alarm_name: str
    priority_score: float
    priority_band: str
    factors: tuple[PriorityFactor, ...]
    recommended_response_time_minutes: int


def _factor(name: str, weight: float, value: float, detail: str) -> PriorityFactor:
    contribution = round(weight * value * MAX_SCORE, _SCORE_DECIMALS)
    return PriorityFactor(name, weight, value, contribution, detail)


def _band_for(score: float) -> tuple[str, int]:
    for band, lowest_score, severity in PRIORITY_BANDS:
        if score >= lowest_score:
            return band, ACK_TARGET_SECONDS[severity] // SECONDS_PER_MINUTE
    raise AssertionError("the last priority band accepts every score")


def score_alarm(
    alarm: Alarm, asset_criticality: Criticality, recurrence_count_30d: int
) -> PriorityScore:
    """Score one alarm from 0 to 100 and place it in a priority band.

    Args:
        alarm: The alarm to score.
        asset_criticality: Criticality of the asset that raised it.
        recurrence_count_30d: Earlier occurrences of the same alarm in the 30
            days before this one. Ten or more saturate the recurrence factor.
    """
    recurrence_value = min(1.0, recurrence_count_30d / RECURRENCE_SATURATION)
    factors = (
        _factor(
            "severity",
            SEVERITY_WEIGHT,
            SEVERITY_VALUE[alarm.severity],
            f"Alarm severity is {alarm.severity.value}.",
        ),
        _factor(
            "asset_criticality",
            CRITICALITY_WEIGHT,
            CRITICALITY_VALUE[asset_criticality],
            f"Asset criticality is {asset_criticality.value}.",
        ),
        _factor(
            "recurrence",
            RECURRENCE_WEIGHT,
            recurrence_value,
            f"{counted(recurrence_count_30d, 'earlier occurrence')} in the previous 30 days.",
        ),
        _factor(
            "alarm_type",
            ALARM_TYPE_WEIGHT,
            ALARM_TYPE_VALUE[alarm.alarm_type],
            f"Alarm type is {alarm.alarm_type.value}.",
        ),
        _factor(
            "alarm_state",
            ALARM_STATE_WEIGHT,
            ALARM_STATE_VALUE[alarm.status],
            f"Alarm is {alarm.status.value}.",
        ),
    )
    score = round(sum(factor.contribution for factor in factors), _SCORE_DECIMALS)
    band, response_minutes = _band_for(score)
    return PriorityScore(
        alarm_id=alarm.alarm_id,
        asset_id=alarm.asset_id,
        asset_name=alarm.asset_name,
        alarm_name=alarm.alarm_name,
        priority_score=score,
        priority_band=band,
        factors=factors,
        recommended_response_time_minutes=response_minutes,
    )
