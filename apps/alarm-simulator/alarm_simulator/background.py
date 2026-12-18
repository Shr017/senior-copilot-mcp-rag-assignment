"""Routine alarms: the everyday alarm load that surrounds the designed scenarios.

Every asset raises its configured alarms now and then during normal operation.
These occurrences are spread at random over the data window. They give the
analytics realistic volumes to work on without containing any pattern.
"""

import random
from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import Final

from alarm_simulator.domain import AlarmType, Asset, Criticality
from alarm_simulator.occurrences import Occurrence, OccurrenceFactory, seconds_between

# Routine alarms per day by asset criticality: critical assets carry more
# instrumentation and so raise more alarms.
ALARMS_PER_DAY: Final[Mapping[Criticality, float]] = {
    Criticality.A: 1.4,
    Criticality.B: 1.0,
    Criticality.C: 0.6,
}
# The feed pumps have no routine alarms: every alarm on them belongs to a
# designed scenario, which keeps the cavitation story free of noise.
SCENARIO_ONLY_TAGS: Final = frozenset({"BFP-101", "BFP-102"})
VOLUME_VARIATION: Final = (0.9, 1.1)
QUIET_PERIOD_BEFORE_REFERENCE: Final = timedelta(minutes=5)

_MINUTE: Final = 60
DURATION_RANGE_SECONDS: Final[Mapping[AlarmType, tuple[int, int]]] = {
    AlarmType.PROCESS: (3 * _MINUTE, 90 * _MINUTE),
    AlarmType.DEVICE: (5 * _MINUTE, 90 * _MINUTE),
    AlarmType.SAFETY: (5 * _MINUTE, 60 * _MINUTE),
    AlarmType.SYSTEM: (10 * _MINUTE, 150 * _MINUTE),
}


def routine_alarms(
    factory: OccurrenceFactory,
    rng: random.Random,
    assets: Sequence[Asset],
    window: timedelta,
) -> list[Occurrence]:
    """Plan the routine alarms of every asset over the data window.

    Args:
        factory: Builds the occurrences.
        rng: Source of randomness; the result depends on nothing else.
        assets: The asset catalogue.
        window: Length of the data window, which ends at the reference time.
    """
    planned: list[Occurrence] = []
    earliest_seconds = int(window.total_seconds())
    latest_seconds = int(QUIET_PERIOD_BEFORE_REFERENCE.total_seconds())
    for asset in assets:
        definitions = [
            definition for definition in asset.alarm_setpoints if definition.relative_frequency > 0
        ]
        if asset.tag in SCENARIO_ONLY_TAGS or not definitions:
            continue
        weights = [definition.relative_frequency for definition in definitions]
        expected = ALARMS_PER_DAY[asset.criticality] * window.days
        for _ in range(round(expected * rng.uniform(*VOLUME_VARIATION))):
            definition = rng.choices(definitions, weights)[0]
            start = factory.before_reference(seconds=rng.randint(latest_seconds, earliest_seconds))
            planned.append(
                factory.make(
                    rng,
                    asset.tag,
                    definition.alarm_name,
                    start,
                    duration=seconds_between(rng, *DURATION_RANGE_SECONDS[definition.alarm_type]),
                )
            )
    return planned
