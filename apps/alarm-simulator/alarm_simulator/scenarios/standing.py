"""Scenarios that set the present state of the plant: alarms still standing."""

import random
from typing import Final

from alarm_simulator.occurrences import Ack, Occurrence, OccurrenceFactory, seconds_between

# Alarms standing unacknowledged at the EastRefinery: tag, alarm, minutes ago.
_EAST_REFINERY_ACTIVE: Final = (
    ("CCP-510", "Low Discharge Pressure", 160),
    ("CTM-501", "Bearing Vibration High", 130),
    ("CPM-502", "High Winding Temperature", 50),
    ("DS-520", "High Interface Level", 35),
    ("FKD-530", "High Level", 12),
)
# Alarms that operators acknowledged and that are still standing: tag, alarm,
# minutes ago.
_STANDING_ACKNOWLEDGED: Final = (
    ("CCP-510", "High Vibration", 150),
    ("DC-401", "High Column Pressure", 120),
    ("PP-420", "High Bearing Temperature", 90),
    ("ST-220", "High Exhaust Temperature", 70),
    ("PGC-301", "High Discharge Temperature", 55),
    ("BLR-200", "High Drum Level", 40),
    ("CDM-503", "Motor Overload", 25),
)
# Alarms the operators have shelved: tag, alarm, days ago.
_SHELVED: Final = (
    ("RB-410", "High Differential Pressure", 12),
    ("HX-320", "High Differential Pressure", 9),
    ("AC-201", "Dryer Fault", 6),
    ("CDM-503", "Drive Communication Failure", 4),
    ("DC-401", "Low Tray Temperature", 2),
)


def east_refinery_active(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """Alarms at the EastRefinery that nobody has acknowledged yet."""
    return [
        factory.make(
            rng,
            tag,
            alarm_name,
            factory.before_reference(minutes=minutes_ago),
            duration=None,
            ack=Ack.NEVER,
        )
        for tag, alarm_name, minutes_ago in _EAST_REFINERY_ACTIVE
    ]


def standing_acknowledged(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """Alarms that were acknowledged promptly and are waiting for the process to recover."""
    return [
        factory.make(
            rng,
            tag,
            alarm_name,
            factory.before_reference(minutes=minutes_ago),
            duration=None,
            ack=seconds_between(rng, 20, 110),
        )
        for tag, alarm_name, minutes_ago in _STANDING_ACKNOWLEDGED
    ]


def shelved_alarms(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """Standing alarms that operators acknowledged and then shelved."""
    return [
        factory.make(
            rng,
            tag,
            alarm_name,
            factory.before_reference(days=days_ago, hours=rng.uniform(0, 8)),
            duration=None,
            shelved=True,
        )
        for tag, alarm_name, days_ago in _SHELVED
    ]
