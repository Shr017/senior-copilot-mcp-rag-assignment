"""Building blocks of alarm generation: planned occurrences and how they play out.

The generator first plans occurrences: which alarm rings on which asset, when,
and how the operator and the process respond. A planned occurrence becomes an
``Alarm`` only at the end, when it is checked against the reference time: an
acknowledgement or a return to normal that would fall after the reference time
has not happened yet.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Final

from alarm_simulator.analytics.common import ACK_TARGET_SECONDS
from alarm_simulator.domain import (
    Alarm,
    AlarmDefinition,
    AlarmStatus,
    Asset,
    Criticality,
    Direction,
    Severity,
)

# Share of alarms that each site's operators acknowledge within the target.
ACK_WITHIN_TARGET_PROBABILITY: Final[Mapping[str, float]] = {
    "NorthPlant": 0.93,
    "SouthPlant": 0.78,
    "EastRefinery": 0.88,
}
OPERATORS_BY_SITE: Final[Mapping[str, tuple[str, ...]]] = {
    "NorthPlant": tuple(f"OP-N{number:02d}" for number in range(1, 9)),
    "SouthPlant": tuple(f"OP-S{number:02d}" for number in range(1, 9)),
    "EastRefinery": tuple(f"OP-E{number:02d}" for number in range(1, 7)),
}

# Alarm priority, 1 highest, from asset criticality and alarm severity.
PRIORITY_MATRIX: Final[Mapping[Criticality, Mapping[Severity, int]]] = {
    Criticality.A: {Severity.CRITICAL: 1, Severity.HIGH: 1, Severity.MEDIUM: 2, Severity.LOW: 3},
    Criticality.B: {Severity.CRITICAL: 1, Severity.HIGH: 2, Severity.MEDIUM: 3, Severity.LOW: 4},
    Criticality.C: {Severity.CRITICAL: 2, Severity.HIGH: 3, Severity.MEDIUM: 4, Severity.LOW: 4},
}

_PROMPT_ACK_SHARE_OF_TARGET: Final = (0.15, 0.95)
_LATE_ACK_SHARE_OF_TARGET: Final = (1.1, 3.0)
_HIGH_EXCURSION: Final = (0.01, 0.10)
_LOW_EXCURSION: Final = (0.02, 0.20)
_VALUE_DECIMALS: Final = 2
_VALUE_RESOLUTION: Final = 10**-_VALUE_DECIMALS


class Ack(Enum):
    """Operator behaviour that is not a fixed acknowledgement delay."""

    TYPICAL = auto()
    NEVER = auto()


@dataclass(frozen=True, slots=True)
class Occurrence:
    """A planned alarm occurrence.

    ``ack_delay`` of ``None`` means the operator never acknowledges it, and
    ``duration`` of ``None`` means the condition never returns to normal.
    """

    asset: Asset
    definition: AlarmDefinition
    start_time: datetime
    ack_delay: timedelta | None
    duration: timedelta | None
    value: float | None
    operator_id: str
    shelved: bool = False

    @property
    def signature(self) -> tuple[str, str]:
        """Identity of the configured alarm this is an occurrence of."""
        return (self.asset.asset_id, self.definition.alarm_name)


class OccurrenceFactory:
    """Plans occurrences with plausible measured values and operator response."""

    def __init__(self, assets: Sequence[Asset], reference_time: datetime) -> None:
        self._assets_by_tag = {asset.tag: asset for asset in assets}
        self.reference_time = reference_time

    def before_reference(self, **delta: float) -> datetime:
        """Return the instant ``timedelta(**delta)`` before the reference time.

        The result is truncated to a whole second, the resolution at which
        alarm times are reported.
        """
        offset = timedelta(seconds=int(timedelta(**delta).total_seconds()))
        return self.reference_time - offset

    def definition(self, tag: str, alarm_name: str) -> AlarmDefinition:
        """Return the definition of ``alarm_name`` on the asset tagged ``tag``."""
        return self._assets_by_tag[tag].alarm_definition(alarm_name)

    def make(
        self,
        rng: random.Random,
        tag: str,
        alarm_name: str,
        start_time: datetime,
        *,
        duration: timedelta | None,
        ack: timedelta | Ack = Ack.TYPICAL,
        shelved: bool = False,
    ) -> Occurrence:
        """Plan one occurrence of ``alarm_name`` on the asset tagged ``tag``.

        Args:
            rng: Source of randomness for the value, operator and typical
                acknowledgement delay.
            tag: Tag of the asset that raises the alarm.
            alarm_name: Name of one of the asset's configured alarms.
            start_time: When the alarm annunciates.
            duration: How long the condition lasts; ``None`` if it persists.
            ack: A fixed acknowledgement delay, or ``Ack.TYPICAL`` to draw one
                from the site's usual behaviour, or ``Ack.NEVER``.
            shelved: Whether the operator has shelved the alarm.
        """
        asset = self._assets_by_tag[tag]
        definition = asset.alarm_definition(alarm_name)
        if ack is Ack.NEVER:
            ack_delay = None
        elif ack is Ack.TYPICAL:
            ack_delay = typical_ack_delay(rng, asset.site, definition.severity)
        else:
            ack_delay = ack
        return Occurrence(
            asset=asset,
            definition=definition,
            start_time=start_time,
            ack_delay=ack_delay,
            duration=duration,
            value=_measured_value(rng, definition),
            operator_id=rng.choice(OPERATORS_BY_SITE[asset.site]),
            shelved=shelved,
        )


def seconds_between(rng: random.Random, low: float, high: float) -> timedelta:
    """Draw a whole number of seconds between ``low`` and ``high`` inclusive."""
    return timedelta(seconds=rng.randint(int(low), int(high)))


def typical_ack_delay(rng: random.Random, site: str, severity: Severity) -> timedelta:
    """Draw an acknowledgement delay that reflects how the site usually responds."""
    target = ACK_TARGET_SECONDS[severity]
    on_time = rng.random() < ACK_WITHIN_TARGET_PROBABILITY[site]
    low, high = _PROMPT_ACK_SHARE_OF_TARGET if on_time else _LATE_ACK_SHARE_OF_TARGET
    return seconds_between(rng, low * target, high * target)


def _measured_value(rng: random.Random, definition: AlarmDefinition) -> float | None:
    """Draw a measurement just past the setpoint, on the alarming side of it.

    The excursion is at least one display resolution step, so that a small
    setpoint never rounds back onto itself.
    """
    if definition.setpoint is None:
        return None
    is_high = definition.direction is Direction.HIGH
    share = rng.uniform(*(_HIGH_EXCURSION if is_high else _LOW_EXCURSION))
    excursion = max(abs(definition.setpoint) * share, _VALUE_RESOLUTION)
    value = definition.setpoint + excursion if is_high else definition.setpoint - excursion
    return round(value, _VALUE_DECIMALS)


def _message(occurrence: Occurrence) -> str:
    asset, definition = occurrence.asset, occurrence.definition
    if definition.setpoint is None or occurrence.value is None:
        return f"{asset.tag} {definition.alarm_name}: {definition.parameter} in alarm state"
    side = "above" if definition.direction is Direction.HIGH else "below"
    return (
        f"{asset.tag} {definition.alarm_name}: {definition.parameter} "
        f"{occurrence.value:g} {definition.unit} is {side} the setpoint of "
        f"{definition.setpoint:g} {definition.unit}"
    )


def _status(shelved: bool, acknowledged: bool, cleared: bool) -> AlarmStatus:
    if shelved:
        return AlarmStatus.SHELVED
    if cleared:
        return AlarmStatus.CLEARED
    if acknowledged:
        return AlarmStatus.ACKNOWLEDGED
    return AlarmStatus.ACTIVE


def _elapsed(start_time: datetime, delay: timedelta | None, now: datetime) -> datetime | None:
    """Return ``start_time + delay`` if that instant has been reached by ``now``."""
    if delay is None or start_time + delay > now:
        return None
    return start_time + delay


def materialise(occurrence: Occurrence, alarm_id: str, reference_time: datetime) -> Alarm:
    """Turn a planned occurrence into the alarm as it stands at the reference time."""
    asset, definition = occurrence.asset, occurrence.definition
    acknowledged_time = _elapsed(occurrence.start_time, occurrence.ack_delay, reference_time)
    cleared_time = _elapsed(occurrence.start_time, occurrence.duration, reference_time)
    return Alarm(
        alarm_id=alarm_id,
        asset_id=asset.asset_id,
        asset_name=asset.asset_name,
        tag=asset.tag,
        site=asset.site,
        unit=asset.unit,
        alarm_name=definition.alarm_name,
        alarm_type=definition.alarm_type,
        severity=definition.severity,
        priority=PRIORITY_MATRIX[asset.criticality][definition.severity],
        status=_status(occurrence.shelved, acknowledged_time is not None, cleared_time is not None),
        message=_message(occurrence),
        parameter=definition.parameter,
        value=occurrence.value,
        setpoint=definition.setpoint,
        unit_of_measure=definition.unit,
        start_time=occurrence.start_time,
        acknowledged_time=acknowledged_time,
        cleared_time=cleared_time,
        operator_id=occurrence.operator_id if acknowledged_time is not None else None,
        shelved=occurrence.shelved,
    )
