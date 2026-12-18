"""Nuisance alarm scenarios: stale instrument alarms and a chattering switch."""

import random
from typing import Final, NamedTuple

from alarm_simulator.occurrences import Ack, Occurrence, OccurrenceFactory, seconds_between
from alarm_simulator.scenarios.planning import HOUR, MINUTE


class _StaleAlarm(NamedTuple):
    """An instrument alarm that keeps standing for hours."""

    tag: str
    alarm_name: str
    past_days_ago: tuple[int, ...]
    standing_hours: tuple[int, int]
    current_standing_hours: int


_STALE_ALARMS: Final = (
    _StaleAlarm("TK-105", "Level Transmitter Fault", (55, 44, 36, 27, 18, 9), (8, 40), 26),
    _StaleAlarm("FCV-115", "Valve Position Deviation", (50, 38, 24, 13, 6), (5, 20), 9),
)
_CHATTER_EPISODE_DAYS: Final = (41, 23, 6)
_CHATTER_OCCURRENCES_PER_EPISODE: Final = (21, 24)


def unit_1_stale_alarms(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """Instrument faults in Unit 1 that stand for hours; the latest still stand."""
    planned: list[Occurrence] = []
    for stale in _STALE_ALARMS:
        shortest_hours, longest_hours = stale.standing_hours
        for days in stale.past_days_ago:
            planned.append(
                factory.make(
                    rng,
                    stale.tag,
                    stale.alarm_name,
                    factory.before_reference(days=days, hours=rng.uniform(0, 12)),
                    duration=seconds_between(rng, shortest_hours * HOUR, longest_hours * HOUR),
                    ack=seconds_between(rng, 20 * MINUTE, 90 * MINUTE),
                )
            )
        planned.append(
            factory.make(
                rng,
                stale.tag,
                stale.alarm_name,
                factory.before_reference(hours=stale.current_standing_hours),
                duration=None,
                ack=Ack.NEVER,
            )
        )
    return planned


def unit_4_chattering(factory: OccurrenceFactory, rng: random.Random) -> list[Occurrence]:
    """The Reflux Drum 402 level switch chatters in three episodes.

    Every occurrence clears by itself in under a minute, before an operator
    could acknowledge it.
    """
    planned: list[Occurrence] = []
    for days in _CHATTER_EPISODE_DAYS:
        start = factory.before_reference(days=days, hours=rng.uniform(0, 12))
        for _ in range(rng.randint(*_CHATTER_OCCURRENCES_PER_EPISODE)):
            planned.append(
                factory.make(
                    rng,
                    "RD-402",
                    "High Level Switch",
                    start,
                    duration=seconds_between(rng, 6, 48),
                    ack=Ack.NEVER,
                )
            )
            start += seconds_between(rng, 70, 300)
    return planned
