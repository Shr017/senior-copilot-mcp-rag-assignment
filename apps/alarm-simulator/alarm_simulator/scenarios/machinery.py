"""Scenarios on rotating machinery: compressor surge and motor trouble."""

import random
from typing import Final

from alarm_simulator.occurrences import Occurrence, OccurrenceFactory
from alarm_simulator.scenarios.planning import MINUTE, after, plan, spread

# Surge events per compressor: tag, events, events followed by high temperature.
_SURGE_PLAN: Final = (("PGC-301", 11, 8), ("RGC-302", 8, 6))

# How long each motor alarm lasts, as (shortest, longest) in seconds.
_VIBRATION: Final = (10 * MINUTE, 45 * MINUTE)
_PUMP_WINDING: Final = (15 * MINUTE, 50 * MINUTE)
_PUMP_STOP: Final = (20 * MINUTE, 80 * MINUTE)
_FAN_OVERLOAD: Final = (5 * MINUTE, 25 * MINUTE)
_FAN_WINDING: Final = (15 * MINUTE, 45 * MINUTE)
_CONVEYOR_STOP: Final = (10 * MINUTE, 60 * MINUTE)


def compressor_surges(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """Surge on the Unit 3 compressors, usually followed by a hot discharge."""
    planned: list[Occurrence] = []
    for tag, events, followed in _SURGE_PLAN:
        surges = spread(factory, rng, events, 112, 2)
        hot_discharge = after(rng, rng.sample(surges, followed), 3 * MINUTE, 12 * MINUTE)
        planned += plan(factory, rng, tag, "Surge Detected", surges, MINUTE, 6 * MINUTE)
        planned += plan(
            factory, rng, tag, "High Discharge Temperature", hot_discharge, 10 * MINUTE, 40 * MINUTE
        )
    return planned


def unit_5_motors(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """Motor trouble in Unit 5.

    On the crude charge pump motor, bearing vibration is usually followed by a
    hot winding and twice by an emergency stop. The cooling tower fan motor
    overloads and then runs hot. The conveyor drive is stopped by hand.
    """
    vibration = spread(factory, rng, 9, 105, 3)
    hot_winding = after(rng, vibration[2:], 4 * MINUTE, 14 * MINUTE)
    emergency_stops = after(rng, hot_winding[-2:], 3 * MINUTE, 10 * MINUTE)
    overloads = spread(factory, rng, 6, 100, 4)
    fan_hot_winding = after(rng, overloads[:4], 5 * MINUTE, 14 * MINUTE)
    conveyor_stops = spread(factory, rng, 3, 95, 10)
    pump_motor, fan_motor, conveyor = "CPM-502", "CTM-501", "CDM-503"
    return [
        *plan(factory, rng, pump_motor, "Bearing Vibration High", vibration, *_VIBRATION),
        *plan(factory, rng, pump_motor, "High Winding Temperature", hot_winding, *_PUMP_WINDING),
        *plan(factory, rng, pump_motor, "Emergency Stop Activated", emergency_stops, *_PUMP_STOP),
        *plan(factory, rng, fan_motor, "Motor Overload", overloads, *_FAN_OVERLOAD),
        *plan(factory, rng, fan_motor, "High Winding Temperature", fan_hot_winding, *_FAN_WINDING),
        *plan(factory, rng, conveyor, "Emergency Stop Activated", conveyor_stops, *_CONVEYOR_STOP),
    ]
