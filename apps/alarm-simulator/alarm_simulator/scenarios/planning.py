"""Helpers the scenarios share for placing events in time and planning alarms."""

import random
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Final

from alarm_simulator.occurrences import Occurrence, OccurrenceFactory, seconds_between

type Scenario = Callable[[OccurrenceFactory, random.Random], list[Occurrence]]

MINUTE: Final = 60
HOUR: Final = 3600


def spread(
    factory: OccurrenceFactory,
    rng: random.Random,
    count: int,
    earliest_days: float,
    latest_days: float,
) -> list[datetime]:
    """Place ``count`` instants between two ages, one in each equal slot.

    One instant per slot keeps events apart, so the chain of alarms that
    follows one event never runs into the next event.
    """
    slot_days = (earliest_days - latest_days) / count
    return [
        factory.before_reference(days=earliest_days - slot_days * (index + rng.uniform(0.15, 0.85)))
        for index in range(count)
    ]


def after(
    rng: random.Random, instants: Sequence[datetime], shortest: int, longest: int
) -> list[datetime]:
    """Return one instant a random lag, in seconds, after each given instant."""
    return [instant + seconds_between(rng, shortest, longest) for instant in instants]


def plan(
    factory: OccurrenceFactory,
    rng: random.Random,
    tag: str,
    alarm_name: str,
    starts: Sequence[datetime],
    shortest: int,
    longest: int,
) -> list[Occurrence]:
    """Plan an occurrence at each start, lasting between the two durations in seconds."""
    return [
        factory.make(rng, tag, alarm_name, start, duration=seconds_between(rng, shortest, longest))
        for start in starts
    ]
