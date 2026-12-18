"""Tests for the bounded store of generated calculations."""

import re
from datetime import UTC, datetime

import pytest

from alarm_simulator.analytics.calculations import CalculationType
from alarm_simulator.calculation_store import (
    CalculationScope,
    CalculationStore,
    UnknownCalculationError,
)

CREATED_AT = datetime(2026, 7, 1, tzinfo=UTC)
SCOPE = CalculationScope(
    site=None,
    unit="Unit 3",
    asset_ids=None,
    start_time=datetime(2026, 5, 1, tzinfo=UTC),
    end_time=datetime(2026, 7, 1, tzinfo=UTC),
)


def test_create_returns_a_record_with_a_fresh_identifier() -> None:
    store = CalculationStore()

    first = store.create(CalculationType.ALARM_FLOOD_INDEX, SCOPE, CREATED_AT)
    second = store.create(CalculationType.ALARM_FLOOD_INDEX, SCOPE, CREATED_AT)

    assert re.fullmatch(r"calc-[0-9a-f]{12}", first.calculation_id)
    assert first.calculation_id != second.calculation_id
    assert first.calculation_type is CalculationType.ALARM_FLOOD_INDEX
    assert first.filters == SCOPE
    assert first.created_at == CREATED_AT


def test_get_returns_what_was_created() -> None:
    store = CalculationStore()
    created = store.create(CalculationType.NUISANCE_ALARM_SCORE, SCOPE, CREATED_AT)

    assert store.get(created.calculation_id) is created


def test_get_rejects_an_unknown_identifier() -> None:
    with pytest.raises(UnknownCalculationError):
        CalculationStore().get("calc-000000000000")


def test_store_evicts_the_oldest_record_when_full() -> None:
    store = CalculationStore(max_calculations=2)
    oldest, middle, newest = (
        store.create(CalculationType.CRITICAL_ALARM_DENSITY, SCOPE, CREATED_AT) for _ in range(3)
    )

    assert len(store) == 2
    assert store.get(middle.calculation_id) is middle
    assert store.get(newest.calculation_id) is newest
    with pytest.raises(UnknownCalculationError):
        store.get(oldest.calculation_id)


def test_store_requires_room_for_at_least_one_record() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        CalculationStore(max_calculations=0)
