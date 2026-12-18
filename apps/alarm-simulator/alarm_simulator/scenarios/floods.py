"""Alarm flood scenarios: an initiating trip and the alarms that follow it."""

import random
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Final

from alarm_simulator.analytics.common import ACK_TARGET_SECONDS
from alarm_simulator.occurrences import Occurrence, OccurrenceFactory, seconds_between
from alarm_simulator.scenarios.planning import MINUTE

# Consequential alarms of each flood, as (tag, alarm name, occurrences).
_BOILER_TRIP_CONSEQUENCES: Final = (
    ("ST-220", "Turbine Trip", 1),
    ("BLR-200", "Flame Failure", 2),
    ("BLR-200", "Low Drum Level", 5),
    ("BLR-200", "High Drum Level", 2),
    ("BLR-200", "High Furnace Pressure", 4),
    ("BLR-200", "Low Feedwater Flow", 4),
    ("BLR-200", "High Steam Pressure", 2),
    ("FDF-210", "Low Air Flow", 4),
    ("FDF-210", "High Vibration", 2),
    ("FDF-210", "Motor Overload", 2),
    ("ST-220", "Low Inlet Steam Pressure", 4),
    ("ST-220", "High Vibration", 2),
    ("ST-220", "High Exhaust Temperature", 2),
    ("AC-201", "Low Discharge Pressure", 1),
    ("IAC-202", "Low Discharge Pressure", 2),
)
_INSTRUMENT_AIR_CONSEQUENCES: Final = (
    ("IAC-202", "Low Discharge Pressure", 3),
    ("IAC-202", "High Discharge Temperature", 1),
    ("IAC-202", "Dryer Fault", 1),
    ("AC-201", "Low Discharge Pressure", 2),
    ("AC-201", "High Discharge Temperature", 1),
    ("BLR-200", "Low Feedwater Flow", 2),
    ("BLR-200", "High Drum Level", 1),
    ("FDF-210", "Low Air Flow", 2),
)
_COMPRESSOR_TRIP_CONSEQUENCES: Final = (
    ("PGC-301", "Surge Detected", 2),
    ("PGC-301", "High Discharge Temperature", 2),
    ("PGC-301", "High Vibration", 1),
    ("PGC-301", "Low Seal Gas Differential Pressure", 2),
    ("RX-310", "Low Feed Flow", 3),
    ("RX-310", "High Bed Differential Temperature", 2),
    ("RX-310", "High Reactor Temperature", 1),
    ("HX-320", "Low Outlet Temperature", 2),
    ("RGC-302", "Surge Detected", 1),
    ("RGC-302", "High Discharge Temperature", 1),
)
# Start offsets of consequential alarms after the initiating event: a flood
# plays out within nine minutes, with alarms at least five seconds apart.
_FLOOD_OFFSETS_SECONDS: Final = range(10, 9 * MINUTE, 5)
_FLOOD_ACK_SLOWDOWN: Final = (2.0, 6.0)


def _overloaded_ack(
    factory: OccurrenceFactory, rng: random.Random, tag: str, alarm_name: str
) -> timedelta:
    """Draw the slow acknowledgement of an operator in the middle of a flood."""
    target = ACK_TARGET_SECONDS[factory.definition(tag, alarm_name).severity]
    least, most = _FLOOD_ACK_SLOWDOWN
    return seconds_between(rng, least * target, most * target)


def _flood(
    factory: OccurrenceFactory,
    rng: random.Random,
    origin: datetime,
    initiator: tuple[str, str],
    consequences: Sequence[tuple[str, str, int]],
) -> list[Occurrence]:
    """Plan a burst of consequential alarms after an initiating event.

    Operators acknowledge slowly during a flood. An alarm that repeats within
    the burst clears briefly before each repeat, as it does on a real panel.
    """
    initiator_tag, initiator_alarm = initiator
    planned = [
        factory.make(
            rng,
            initiator_tag,
            initiator_alarm,
            origin,
            duration=seconds_between(rng, 30 * MINUTE, 90 * MINUTE),
            ack=_overloaded_ack(factory, rng, initiator_tag, initiator_alarm),
        )
    ]
    for tag, alarm_name, count in consequences:
        offsets = sorted(rng.sample(_FLOOD_OFFSETS_SECONDS, count))
        for index, offset in enumerate(offsets):
            if index == count - 1:
                duration = seconds_between(rng, 8 * MINUTE, 50 * MINUTE)
            else:
                duration = seconds_between(rng, 1, offsets[index + 1] - offset - 1)
            planned.append(
                factory.make(
                    rng,
                    tag,
                    alarm_name,
                    origin + timedelta(seconds=offset),
                    duration=duration,
                    ack=_overloaded_ack(factory, rng, tag, alarm_name),
                )
            )
    return planned


def boiler_2_trip_flood(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """The Unit 2 alarm flood: Boiler 2 trips and 40 alarms ring within ten minutes."""
    origin = factory.before_reference(days=20) + timedelta(hours=3, minutes=12)
    return _flood(factory, rng, origin, ("BLR-200", "Boiler Trip"), _BOILER_TRIP_CONSEQUENCES)


def instrument_air_upset(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """A smaller Unit 2 flood after the instrument air compressor loses oil pressure."""
    origin = factory.before_reference(days=47) + timedelta(hours=14, minutes=41)
    return _flood(
        factory, rng, origin, ("IAC-202", "Low Lube Oil Pressure"), _INSTRUMENT_AIR_CONSEQUENCES
    )


def process_gas_compressor_trip(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """A smaller Unit 3 flood after Process Gas Compressor 301 loses oil pressure."""
    origin = factory.before_reference(days=33) + timedelta(hours=9, minutes=27)
    return _flood(
        factory, rng, origin, ("PGC-301", "Low Lube Oil Pressure"), _COMPRESSOR_TRIP_CONSEQUENCES
    )
