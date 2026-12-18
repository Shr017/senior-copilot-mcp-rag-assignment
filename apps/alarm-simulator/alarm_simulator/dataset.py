"""Deterministic generation of the alarm dataset.

The dataset is a pure function of a seed and a reference time. The same two
inputs always give the same alarms with the same identifiers, on any machine,
which is what lets tests and demonstrations quote exact numbers.

The data window is the 120 days that end at the reference time. Every time in
the dataset is derived from the reference time, so anchoring the simulator to
the current time moves the whole history with it.
"""

import random
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from alarm_simulator.background import routine_alarms
from alarm_simulator.catalog import build_catalog
from alarm_simulator.domain import Alarm, Asset
from alarm_simulator.occurrences import Occurrence, OccurrenceFactory, materialise
from alarm_simulator.scenarios import SCENARIOS

DATA_WINDOW: Final = timedelta(days=120)
ALARM_ID_FORMAT: Final = "ALM-{:06d}"
BACKGROUND_STREAM: Final = "background"


@dataclass(frozen=True, slots=True)
class Dataset:
    """The assets and the alarm history served by the simulator.

    Alarms are ordered by start time, and their identifiers increase in the
    same order.
    """

    seed: int
    reference_time: datetime
    window_start: datetime
    assets: tuple[Asset, ...]
    alarms: tuple[Alarm, ...]


def _stream(seed: int, name: str) -> random.Random:
    """Return an independent random stream for one part of the generation.

    Giving each scenario its own stream means that changing one scenario
    leaves the alarms of all the others exactly as they were.
    """
    return random.Random(f"{seed}:{name}")  # noqa: S311 - simulation data, not security


def _overlaps(candidate: Occurrence, kept: Iterable[Occurrence]) -> bool:
    """Return True if ``candidate`` would ring while a kept occurrence stands."""
    candidate_end = _end_of(candidate)
    for other in kept:
        other_end = _end_of(other)
        starts_before_other_ends = other_end is None or candidate.start_time < other_end
        ends_after_other_starts = candidate_end is None or other.start_time < candidate_end
        if starts_before_other_ends and ends_after_other_starts:
            return True
    return False


def _end_of(occurrence: Occurrence) -> datetime | None:
    if occurrence.duration is None:
        return None
    return occurrence.start_time + occurrence.duration


def _without_overlaps(planned: Iterable[Occurrence]) -> list[Occurrence]:
    """Drop occurrences that overlap an earlier-listed one of the same alarm.

    An alarm cannot annunciate again while it is still standing. Occurrences
    listed first win, so designed scenarios take precedence over routine
    alarms when the two collide.
    """
    kept_by_signature: defaultdict[tuple[str, str], list[Occurrence]] = defaultdict(list)
    for occurrence in planned:
        kept = kept_by_signature[occurrence.signature]
        if not _overlaps(occurrence, kept):
            kept.append(occurrence)
    return [occurrence for kept in kept_by_signature.values() for occurrence in kept]


def build_dataset(seed: int, reference_time: datetime) -> Dataset:
    """Generate the dataset for ``seed`` anchored at ``reference_time``.

    Args:
        seed: Seed of the pseudo-random generator.
        reference_time: The "now" of the simulated plant. It is truncated to
            a whole second, the resolution of alarm times.
    """
    reference_time = reference_time.replace(microsecond=0)
    assets = build_catalog()
    factory = OccurrenceFactory(assets, reference_time)
    planned: list[Occurrence] = []
    for name, scenario in SCENARIOS.items():
        planned += scenario(factory, _stream(seed, name))
    planned += routine_alarms(factory, _stream(seed, BACKGROUND_STREAM), assets, DATA_WINDOW)
    ordered = sorted(
        _without_overlaps(planned),
        key=lambda occurrence: (occurrence.start_time, occurrence.signature),
    )
    alarms = tuple(
        materialise(occurrence, ALARM_ID_FORMAT.format(number), reference_time)
        for number, occurrence in enumerate(ordered, start=1)
    )
    return Dataset(
        seed=seed,
        reference_time=reference_time,
        window_start=reference_time - DATA_WINDOW,
        assets=assets,
        alarms=alarms,
    )
