"""Tests for the in-memory query layer: filtering, sorting and pagination."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from alarm_simulator.dataset import Dataset
from alarm_simulator.domain import Alarm, AlarmStatus, AlarmType, Severity
from alarm_simulator.repository import (
    AlarmFilter,
    AlarmNotFoundError,
    AlarmRepository,
    AssetNotFoundError,
    SortField,
    SortOrder,
    paginate,
    sort_alarms,
)


@pytest.fixture(scope="module")
def repository(dataset: Dataset) -> AlarmRepository:
    return AlarmRepository(dataset)


def test_get_asset_and_get_alarm_return_the_identified_objects(
    repository: AlarmRepository,
) -> None:
    assert repository.get_asset("AST-1001").tag == "BFP-101"
    assert repository.get_alarm("ALM-000001") is repository.dataset.alarms[0]


def test_lookups_raise_for_unknown_identifiers(repository: AlarmRepository) -> None:
    with pytest.raises(AssetNotFoundError):
        repository.get_asset("AST-9999")
    with pytest.raises(AlarmNotFoundError):
        repository.get_alarm("ALM-999999")


def test_find_alarms_without_criteria_returns_everything_in_time_order(
    repository: AlarmRepository,
) -> None:
    assert repository.find_alarms(AlarmFilter()) == list(repository.dataset.alarms)


@pytest.mark.parametrize(
    ("criteria", "predicate"),
    [
        (AlarmFilter(asset_ids=frozenset({"AST-1001"})), lambda a: a.asset_id == "AST-1001"),
        (
            AlarmFilter(asset_ids=frozenset({"AST-1001", "AST-3001"})),
            lambda a: a.asset_id in {"AST-1001", "AST-3001"},
        ),
        (AlarmFilter(site="SouthPlant"), lambda a: a.site == "SouthPlant"),
        (AlarmFilter(site="southplant"), lambda a: a.site == "SouthPlant"),
        (AlarmFilter(unit="unit 2"), lambda a: a.unit == "Unit 2"),
        (
            AlarmFilter(severities=frozenset({Severity.HIGH, Severity.CRITICAL})),
            lambda a: a.severity in {Severity.HIGH, Severity.CRITICAL},
        ),
        (
            AlarmFilter(minimum_severity=Severity.HIGH),
            lambda a: a.severity in {Severity.HIGH, Severity.CRITICAL},
        ),
        (
            AlarmFilter(statuses=frozenset({AlarmStatus.ACTIVE})),
            lambda a: a.status is AlarmStatus.ACTIVE,
        ),
        (
            AlarmFilter(alarm_types=frozenset({AlarmType.SAFETY})),
            lambda a: a.alarm_type is AlarmType.SAFETY,
        ),
        (
            AlarmFilter(site="EastRefinery", statuses=frozenset({AlarmStatus.ACTIVE})),
            lambda a: a.site == "EastRefinery" and a.status is AlarmStatus.ACTIVE,
        ),
    ],
)
def test_find_alarms_applies_each_criterion(
    repository: AlarmRepository, criteria: AlarmFilter, predicate: Callable[[Alarm], bool]
) -> None:
    expected = [alarm for alarm in repository.dataset.alarms if predicate(alarm)]

    found = repository.find_alarms(criteria)

    assert found
    assert found == expected


def test_find_alarms_treats_the_time_range_as_half_open(repository: AlarmRepository) -> None:
    alarms = repository.dataset.alarms
    first, second = alarms[100].start_time, alarms[200].start_time

    found = repository.find_alarms(AlarmFilter(start_time=first, end_time=second))

    assert found[0].start_time == first
    assert all(first <= alarm.start_time < second for alarm in found)
    assert alarms[200] not in found
    assert found == [alarm for alarm in alarms if first <= alarm.start_time < second]


def test_find_alarms_returns_nothing_for_an_unknown_asset(repository: AlarmRepository) -> None:
    assert repository.find_alarms(AlarmFilter(asset_ids=frozenset({"AST-9999"}))) == []


def test_occurrences_of_returns_the_same_alarm_on_the_same_asset(
    repository: AlarmRepository,
) -> None:
    alarm = next(a for a in repository.dataset.alarms if a.alarm_name == "Low Suction Pressure")

    occurrences = repository.occurrences_of(alarm)

    assert len(occurrences) == 22
    assert {(o.asset_id, o.alarm_name) for o in occurrences} == {
        ("AST-1001", "Low Suction Pressure")
    }
    assert repository.alarms_of_asset("AST-9999") == ()


def test_sort_alarms_orders_by_start_time(make_alarm: Callable[..., Alarm]) -> None:
    alarms = [make_alarm(300), make_alarm(100), make_alarm(200)]

    ascending = sort_alarms(alarms, SortField.START_TIME, SortOrder.ASC)
    descending = sort_alarms(alarms, SortField.START_TIME, SortOrder.DESC)

    assert [alarm.start_time for alarm in ascending] == sorted(a.start_time for a in alarms)
    assert descending == ascending[::-1]


def test_sort_alarms_orders_severity_by_rank_not_by_name(
    make_alarm: Callable[..., Alarm],
) -> None:
    unordered = (Severity.HIGH, Severity.LOW, Severity.CRITICAL, Severity.MEDIUM)
    alarms = [make_alarm(severity=severity) for severity in unordered]

    ordered = sort_alarms(alarms, SortField.SEVERITY, SortOrder.DESC)

    assert [alarm.severity for alarm in ordered] == [
        Severity.CRITICAL,
        Severity.HIGH,
        Severity.MEDIUM,
        Severity.LOW,
    ]


def test_sort_alarms_orders_by_priority(make_alarm: Callable[..., Alarm]) -> None:
    alarms = [make_alarm(priority=priority) for priority in (3, 1, 4, 2)]

    ordered = sort_alarms(alarms, SortField.PRIORITY, SortOrder.ASC)

    assert [alarm.priority for alarm in ordered] == [1, 2, 3, 4]


@pytest.mark.parametrize("order", [SortOrder.ASC, SortOrder.DESC])
def test_sort_alarms_puts_alarms_without_a_value_last(
    make_alarm: Callable[..., Alarm], order: SortOrder
) -> None:
    unacknowledged = make_alarm(0)
    slow = make_alarm(10, ack=500, clear=900)
    fast = make_alarm(20, ack=50, clear=100)

    by_ack = sort_alarms([unacknowledged, slow, fast], SortField.ACK_DELAY_SECONDS, order)
    by_duration = sort_alarms([unacknowledged, slow, fast], SortField.DURATION_SECONDS, order)

    expected = [fast, slow] if order is SortOrder.ASC else [slow, fast]
    assert by_ack == [*expected, unacknowledged]
    assert by_duration == [*expected, unacknowledged]


def test_sort_alarms_breaks_ties_by_identifier_in_the_sort_direction(
    make_alarm: Callable[..., Alarm],
) -> None:
    first, second, third = (make_alarm(0) for _ in range(3))

    ascending = sort_alarms([second, third, first], SortField.SEVERITY, SortOrder.ASC)
    descending = sort_alarms([second, third, first], SortField.SEVERITY, SortOrder.DESC)

    assert ascending == [first, second, third]
    assert descending == [third, second, first]


@pytest.mark.parametrize(
    ("page", "page_size", "expected_offsets", "total_pages", "has_next", "has_previous"),
    [
        (1, 10, range(0, 10), 3, True, False),
        (2, 10, range(10, 20), 3, True, True),
        (3, 10, range(20, 25), 3, False, True),
        (4, 10, range(0), 3, False, True),
        (1, 25, range(0, 25), 1, False, False),
        (1, 500, range(0, 25), 1, False, False),
        (25, 1, range(24, 25), 25, False, True),
    ],
)
def test_paginate_computes_the_page_and_its_position(
    make_alarm: Callable[..., Alarm],
    t0: datetime,
    page: int,
    page_size: int,
    expected_offsets: range,
    total_pages: int,
    has_next: bool,
    has_previous: bool,
) -> None:
    alarms = [make_alarm(offset) for offset in range(25)]

    result = paginate(alarms, page, page_size)

    assert [alarm.start_time for alarm in result.items] == [
        t0 + timedelta(seconds=offset) for offset in expected_offsets
    ]
    assert (result.page, result.page_size, result.total_items) == (page, page_size, 25)
    assert result.total_pages == total_pages
    assert result.has_next is has_next
    assert result.has_previous is has_previous


def test_paginate_handles_an_empty_result() -> None:
    result = paginate([], 1, 50)

    assert result.items == ()
    assert (result.total_items, result.total_pages) == (0, 0)
    assert result.has_next is False
    assert result.has_previous is False


def test_list_alarms_filters_sorts_and_paginates(repository: AlarmRepository) -> None:
    criteria = AlarmFilter(asset_ids=frozenset({"AST-1001"}))

    page = repository.list_alarms(
        criteria, sort_by=SortField.START_TIME, sort_order=SortOrder.DESC, page=2, page_size=5
    )

    everything = repository.find_alarms(criteria)[::-1]
    assert list(page.items) == everything[5:10]
    assert page.total_items == len(everything)
