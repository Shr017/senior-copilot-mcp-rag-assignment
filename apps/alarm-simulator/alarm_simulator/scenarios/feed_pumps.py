"""Scenarios on the boiler feed pumps of Unit 1."""

import random
from datetime import timedelta
from typing import Final

from alarm_simulator.occurrences import Ack, Occurrence, OccurrenceFactory, seconds_between
from alarm_simulator.scenarios.planning import HOUR, MINUTE, after, plan, spread

# Low Suction Pressure on BFP-101: occurrences per period, as (earliest days
# before the reference time, latest days before it, count). The rate rises.
_LOW_SUCTION_PERIODS: Final = ((90, 60, 4), (60, 30, 6), (30, 1, 11))
_VIBRATION_AFTER_LOW_SUCTION: Final = 9
_BEARING_HEAT_AFTER_VIBRATION: Final = 8
_LOW_FLOW_AFTER_LOW_SUCTION: Final = 6
_SEAL_LEAKS: Final = 2
_STANDBY_TEST_RUN_ALARMS: Final = (
    "Motor Overload",
    "Low Discharge Flow",
    "Motor Overload",
    "High Bearing Temperature",
    "Low Discharge Flow",
)


def bfp_101_cavitation(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """Suction strainer fouling on Boiler Feed Pump 101.

    Low suction pressure recurs with a rising rate. The most recent
    occurrences are followed by high vibration within 2 to 10 minutes, the
    signature of cavitation, and most of those by a hot bearing 10 to 30
    minutes later. The latest low suction pressure alarm is still standing.
    """
    tag = "BFP-101"
    low_suction = [
        start
        for earliest, latest, count in _LOW_SUCTION_PERIODS
        for start in spread(factory, rng, count, earliest, latest)
    ]
    most_recent_first = sorted(low_suction, reverse=True)
    vibration = after(
        rng, most_recent_first[:_VIBRATION_AFTER_LOW_SUCTION], 2 * MINUTE, 10 * MINUTE
    )
    bearing_heat = after(rng, vibration[:_BEARING_HEAT_AFTER_VIBRATION], 10 * MINUTE, 30 * MINUTE)
    bearing_heat += spread(factory, rng, 3, 88, 35)
    seal_leaks = after(rng, vibration[:_SEAL_LEAKS], 40 * MINUTE, 90 * MINUTE)
    low_flow = after(
        rng, rng.sample(low_suction, _LOW_FLOW_AFTER_LOW_SUCTION), 1 * MINUTE, 5 * MINUTE
    )
    low_flow += spread(factory, rng, 8, 89, 2)
    overloads = spread(factory, rng, 4, 85, 5)
    standing = factory.make(
        rng,
        tag,
        "Low Suction Pressure",
        factory.before_reference(minutes=130),
        duration=None,
        ack=timedelta(seconds=140),
    )
    return [
        *plan(factory, rng, tag, "Low Suction Pressure", low_suction, 8 * MINUTE, 45 * MINUTE),
        standing,
        *plan(factory, rng, tag, "High Vibration", vibration, 10 * MINUTE, 40 * MINUTE),
        *plan(factory, rng, tag, "High Bearing Temperature", bearing_heat, 15 * MINUTE, HOUR),
        *plan(factory, rng, tag, "Seal Leak Detected", seal_leaks, 30 * MINUTE, 2 * HOUR),
        *plan(factory, rng, tag, "Low Discharge Flow", low_flow, 5 * MINUTE, 30 * MINUTE),
        *plan(factory, rng, tag, "Motor Overload", overloads, 3 * MINUTE, 20 * MINUTE),
    ]


def bfp_102_standby(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """The standby feed pump: a few alarms from test runs and one standing fault."""
    tag = "BFP-102"
    starts = spread(factory, rng, len(_STANDBY_TEST_RUN_ALARMS), 115, 8)
    planned = [
        factory.make(
            rng, tag, alarm_name, start, duration=seconds_between(rng, 4 * MINUTE, 25 * MINUTE)
        )
        for alarm_name, start in zip(_STANDBY_TEST_RUN_ALARMS, starts, strict=True)
    ]
    planned.append(
        factory.make(
            rng,
            tag,
            "Motor Space Heater Fault",
            factory.before_reference(hours=5),
            duration=None,
            ack=Ack.NEVER,
        )
    )
    return planned
