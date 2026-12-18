"""Value objects of the alarm domain: assets, alarm definitions and alarms.

These types are the vocabulary shared by the catalogue, the dataset generator,
the repository and the analytics. They are immutable and carry no behaviour
beyond values derived from their own fields.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Final


class Severity(StrEnum):
    """How serious the consequence of an unanswered alarm is."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        """Position on the severity scale; a higher rank is more severe."""
        return SEVERITY_ORDER.index(self)


SEVERITY_ORDER: Final = (Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL)


class AlarmType(StrEnum):
    """What kind of condition an alarm reports."""

    PROCESS = "process"
    SAFETY = "safety"
    DEVICE = "device"
    SYSTEM = "system"


class AlarmStatus(StrEnum):
    """Where an alarm is in its life cycle."""

    ACTIVE = "active"
    ACKNOWLEDGED = "acknowledged"
    CLEARED = "cleared"
    SHELVED = "shelved"


class Direction(StrEnum):
    """Which way a measurement crosses its setpoint to raise the alarm.

    ``STATE`` is for discrete alarms, such as a trip or a switch, that have no
    analogue setpoint.
    """

    HIGH = "high"
    LOW = "low"
    STATE = "state"


class Criticality(StrEnum):
    """Importance of an asset to production and safety; ``A`` is the highest."""

    A = "A"
    B = "B"
    C = "C"


@dataclass(frozen=True, slots=True)
class DesignLimit:
    """An operating or protective limit of an asset; either bound may be absent."""

    parameter: str
    unit: str
    low: float | None
    high: float | None


@dataclass(frozen=True, slots=True)
class AlarmDefinition:
    """A configured alarm of an asset: what is measured and where it alarms.

    ``relative_frequency`` weighs how often the alarm appears in routine
    operation relative to the other alarms of the same asset. Zero means the
    alarm only occurs as part of a designed scenario.
    """

    alarm_name: str
    alarm_type: AlarmType
    severity: Severity
    parameter: str
    unit: str | None
    setpoint: float | None
    direction: Direction
    relative_frequency: float = 1.0


@dataclass(frozen=True, slots=True)
class RelatedAsset:
    """A link from one asset to another, for example a pump to its standby."""

    asset_id: str
    asset_name: str
    tag: str
    relationship: str


@dataclass(frozen=True, slots=True)
class Asset:
    """A piece of plant equipment together with its engineering metadata."""

    asset_id: str
    asset_name: str
    tag: str
    asset_type: str
    site: str
    unit: str
    area: str
    criticality: Criticality
    manufacturer: str
    model: str
    installed_on: date
    parent_system: str
    description: str
    design_limits: tuple[DesignLimit, ...]
    alarm_setpoints: tuple[AlarmDefinition, ...]
    related_assets: tuple[RelatedAsset, ...]
    maintenance_strategy: str

    def alarm_definition(self, alarm_name: str) -> AlarmDefinition:
        """Return the definition of the named alarm.

        Raises:
            KeyError: If the asset has no alarm of that name.
        """
        for definition in self.alarm_setpoints:
            if definition.alarm_name == alarm_name:
                return definition
        raise KeyError(f"{self.tag} has no alarm named {alarm_name!r}")


@dataclass(frozen=True, slots=True)
class Alarm:
    """One occurrence of an alarm, from annunciation to return to normal.

    ``acknowledged_time`` and ``cleared_time`` are ``None`` until the operator
    acknowledges the alarm and until the condition returns to normal.
    """

    alarm_id: str
    asset_id: str
    asset_name: str
    tag: str
    site: str
    unit: str
    alarm_name: str
    alarm_type: AlarmType
    severity: Severity
    priority: int
    status: AlarmStatus
    message: str
    parameter: str
    value: float | None
    setpoint: float | None
    unit_of_measure: str | None
    start_time: datetime
    acknowledged_time: datetime | None
    cleared_time: datetime | None
    operator_id: str | None
    shelved: bool

    @property
    def ack_delay_seconds(self) -> int | None:
        """Seconds from annunciation to acknowledgement, if acknowledged."""
        if self.acknowledged_time is None:
            return None
        return int((self.acknowledged_time - self.start_time).total_seconds())

    @property
    def duration_seconds(self) -> int | None:
        """Seconds from annunciation to return to normal, if cleared."""
        if self.cleared_time is None:
            return None
        return int((self.cleared_time - self.start_time).total_seconds())
