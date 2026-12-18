"""Tests for dataset generation: determinism and structural invariants."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest

from alarm_simulator.dataset import DATA_WINDOW, Dataset, build_dataset
from alarm_simulator.domain import Alarm, AlarmStatus

SEED = 20260701
REFERENCE_TIME = datetime(2026, 7, 1, tzinfo=UTC)


def test_build_dataset_is_deterministic(dataset: Dataset) -> None:
    again = build_dataset(seed=SEED, reference_time=REFERENCE_TIME)

    assert again == dataset


def test_build_dataset_changes_with_the_seed(dataset: Dataset) -> None:
    other = build_dataset(seed=SEED + 1, reference_time=REFERENCE_TIME)

    assert other.alarms != dataset.alarms
    assert other.assets == dataset.assets


def test_build_dataset_has_a_realistic_volume(dataset: Dataset) -> None:
    assert 2500 <= len(dataset.alarms) <= 4000
    assert len(dataset.assets) == 24


def test_build_dataset_numbers_alarms_in_start_time_order(dataset: Dataset) -> None:
    identifiers = [alarm.alarm_id for alarm in dataset.alarms]
    start_times = [alarm.start_time for alarm in dataset.alarms]

    assert identifiers == [f"ALM-{number:06d}" for number in range(1, len(identifiers) + 1)]
    assert start_times == sorted(start_times)


def test_build_dataset_keeps_every_time_inside_the_data_window(dataset: Dataset) -> None:
    assert dataset.reference_time == REFERENCE_TIME
    assert dataset.window_start == REFERENCE_TIME - timedelta(days=120)
    for alarm in dataset.alarms:
        assert dataset.window_start <= alarm.start_time < REFERENCE_TIME
        for moment in (alarm.acknowledged_time, alarm.cleared_time):
            assert moment is None or alarm.start_time <= moment <= REFERENCE_TIME
        assert alarm.start_time.microsecond == 0


def test_build_dataset_gives_each_alarm_a_status_that_matches_its_times(
    dataset: Dataset,
) -> None:
    for alarm in dataset.alarms:
        if alarm.status is AlarmStatus.ACTIVE:
            assert alarm.acknowledged_time is None
            assert alarm.cleared_time is None
            assert alarm.operator_id is None
        elif alarm.status is AlarmStatus.ACKNOWLEDGED:
            assert alarm.acknowledged_time is not None
            assert alarm.cleared_time is None
        elif alarm.status is AlarmStatus.CLEARED:
            assert alarm.cleared_time is not None
        else:
            assert alarm.shelved
            assert alarm.cleared_time is None
        assert alarm.shelved == (alarm.status is AlarmStatus.SHELVED)
        assert (alarm.operator_id is None) == (alarm.acknowledged_time is None)


def test_build_dataset_uses_every_status(dataset: Dataset) -> None:
    assert {alarm.status for alarm in dataset.alarms} == set(AlarmStatus)


def test_build_dataset_never_repeats_an_alarm_that_is_still_standing(dataset: Dataset) -> None:
    occurrences: defaultdict[tuple[str, str], list[Alarm]] = defaultdict(list)
    for alarm in dataset.alarms:
        occurrences[(alarm.asset_id, alarm.alarm_name)].append(alarm)

    for signature, alarms in occurrences.items():
        for earlier, later in pairwise(alarms):
            assert earlier.cleared_time is not None, signature
            assert earlier.cleared_time <= later.start_time, signature


def test_build_dataset_takes_alarm_attributes_from_the_catalogue(dataset: Dataset) -> None:
    assets = {asset.asset_id: asset for asset in dataset.assets}

    for alarm in dataset.alarms:
        asset = assets[alarm.asset_id]
        definition = asset.alarm_definition(alarm.alarm_name)
        assert (alarm.asset_name, alarm.tag, alarm.site, alarm.unit) == (
            asset.asset_name,
            asset.tag,
            asset.site,
            asset.unit,
        )
        assert alarm.severity is definition.severity
        assert alarm.alarm_type is definition.alarm_type
        assert alarm.setpoint == definition.setpoint
        assert 1 <= alarm.priority <= 4
        assert alarm.tag in alarm.message


def test_build_dataset_puts_measured_values_on_the_alarming_side(dataset: Dataset) -> None:
    assets = {asset.asset_id: asset for asset in dataset.assets}

    for alarm in dataset.alarms:
        direction = assets[alarm.asset_id].alarm_definition(alarm.alarm_name).direction
        if alarm.setpoint is None:
            assert alarm.value is None
        elif direction.value == "high":
            assert alarm.value is not None
            assert alarm.value > alarm.setpoint
        else:
            assert alarm.value is not None
            assert alarm.value < alarm.setpoint


def test_build_dataset_moves_with_the_reference_time(dataset: Dataset) -> None:
    shift = timedelta(days=170, hours=9, minutes=30)

    shifted = build_dataset(seed=SEED, reference_time=REFERENCE_TIME + shift)

    assert len(shifted.alarms) == len(dataset.alarms)
    assert shifted.reference_time - shifted.window_start == DATA_WINDOW
    for original, moved in zip(dataset.alarms, shifted.alarms, strict=True):
        assert moved.alarm_id == original.alarm_id
        assert moved.alarm_name == original.alarm_name
        assert moved.start_time == original.start_time + shift
        assert moved.status is original.status
        assert moved.duration_seconds == original.duration_seconds


def test_build_dataset_truncates_the_reference_time_to_a_whole_second() -> None:
    reference = datetime(2026, 7, 1, 12, 0, 0, 987654, tzinfo=UTC)

    generated = build_dataset(seed=SEED, reference_time=reference)

    assert generated.reference_time == datetime(2026, 7, 1, 12, tzinfo=UTC)


@pytest.mark.parametrize("seed", [1, 42, 20260702])
def test_build_dataset_keeps_its_invariants_for_other_seeds(seed: int) -> None:
    generated = build_dataset(seed=seed, reference_time=REFERENCE_TIME)

    assert 2500 <= len(generated.alarms) <= 4000
    low_suction = [
        alarm
        for alarm in generated.alarms
        if alarm.tag == "BFP-101" and alarm.alarm_name == "Low Suction Pressure"
    ]
    assert len(low_suction) == 22
    assert low_suction[-1].status is AlarmStatus.ACKNOWLEDGED
