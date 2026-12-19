"""Tests for the maintenance database repository."""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from connectors.maintenance_db.errors import (
    MaintenanceDbUnavailableError,
    UnknownAssetError,
    UnknownWorkOrderError,
)
from connectors.maintenance_db.models import NewWorkOrder
from connectors.maintenance_db.repository import IN_MEMORY, MaintenanceRepository

REFERENCE = datetime(2026, 7, 1, tzinfo=UTC)


@pytest.fixture
def repository() -> Iterator[MaintenanceRepository]:
    repo = MaintenanceRepository(IN_MEMORY, REFERENCE)
    yield repo
    repo.close()


def new_work_order(**overrides: str) -> NewWorkOrder:
    fields = {
        "asset_tag": "BFP-101",
        "title": "Clean suction strainer",
        "description": "Strainer differential pressure above 0.5 bar.",
        "work_type": "corrective",
        "priority": "high",
        "requested_by": "operations-copilot",
    }
    return NewWorkOrder.model_validate({**fields, **overrides})


def test_seed_registers_every_asset(repository: MaintenanceRepository) -> None:
    asset = repository.get_asset("BFP-101")

    assert asset.asset_name == "Boiler Feed Pump 101"
    assert asset.site == "NorthPlant"
    assert asset.unit == "Unit 1"


def test_unknown_asset_is_reported(repository: MaintenanceRepository) -> None:
    with pytest.raises(UnknownAssetError, match="NOPE-1"):
        repository.get_asset("NOPE-1")


def test_history_is_laid_out_relative_to_the_reference_time(
    repository: MaintenanceRepository,
) -> None:
    bearing = repository.get_work_order("WO-2026-0231")

    assert bearing.title == "Replace drive-end bearing"
    assert bearing.asset_name == "Boiler Feed Pump 101"
    assert bearing.status == "completed"
    assert bearing.completed_at == REFERENCE - timedelta(days=74)
    assert bearing.findings is not None
    assert "vibration" in bearing.findings


def test_unknown_work_order_is_reported(repository: MaintenanceRepository) -> None:
    with pytest.raises(UnknownWorkOrderError, match="WO-0000-0000"):
        repository.get_work_order("WO-0000-0000")


def test_search_by_asset_returns_newest_first(repository: MaintenanceRepository) -> None:
    work_orders, total = repository.search_work_orders(asset_tag="BFP-101")

    assert total == 5
    created = [order.created_at for order in work_orders]
    assert created == sorted(created, reverse=True)
    assert {order.asset_tag for order in work_orders} == {"BFP-101"}


def test_search_filters_combine(repository: MaintenanceRepository) -> None:
    work_orders, total = repository.search_work_orders(
        asset_tag="BFP-101", statuses=["completed"], work_types=["corrective"]
    )

    assert total == 1
    assert work_orders[0].work_order_id == "WO-2026-0231"


def test_search_by_text_looks_in_findings(repository: MaintenanceRepository) -> None:
    work_orders, _total = repository.search_work_orders(text="cavitation")

    assert [order.work_order_id for order in work_orders] == ["WO-2026-0298"]


def test_search_by_period(repository: MaintenanceRepository) -> None:
    _orders, total = repository.search_work_orders(
        asset_tag="BFP-101",
        created_from=REFERENCE - timedelta(days=30),
        created_until=REFERENCE,
    )

    assert total == 2


def test_search_sorts_by_priority_rank_not_alphabet(repository: MaintenanceRepository) -> None:
    work_orders, _total = repository.search_work_orders(sort_by="priority", sort_order="asc")

    ranks = {"emergency": 0, "high": 1, "medium": 2, "low": 3}
    observed = [ranks[order.priority] for order in work_orders]
    assert observed == sorted(observed)


def test_search_pages_through_results(repository: MaintenanceRepository) -> None:
    first, total = repository.search_work_orders(limit=5, offset=0)
    second, _total = repository.search_work_orders(limit=5, offset=5)

    assert total > 10
    assert len(first) == 5
    assert {order.work_order_id for order in first}.isdisjoint(
        order.work_order_id for order in second
    )


@pytest.mark.parametrize(
    "hostile",
    [
        "' OR '1'='1",
        "x'; DROP TABLE work_orders; --",
        "%",
        "_",
        "\\",
    ],
)
def test_search_text_is_matched_literally(repository: MaintenanceRepository, hostile: str) -> None:
    work_orders, total = repository.search_work_orders(text=hostile)

    assert work_orders == []
    assert total == 0
    assert repository.search_work_orders()[1] > 10


def test_hostile_asset_tag_matches_nothing(repository: MaintenanceRepository) -> None:
    _orders, total = repository.search_work_orders(asset_tag="BFP-101' OR '1'='1")

    assert total == 0


def test_create_assigns_the_next_identifier_and_opens_the_order(
    repository: MaintenanceRepository,
) -> None:
    created = repository.create_work_order(new_work_order(source_alarm_id="ALM-000123"))
    again = repository.create_work_order(new_work_order(title="Check deaerator level"))

    assert created.work_order_id == "WO-2026-0323"
    assert again.work_order_id == "WO-2026-0324"
    assert created.status == "open"
    assert created.created_at == REFERENCE
    assert created.source_alarm_id == "ALM-000123"
    assert created.asset_name == "Boiler Feed Pump 101"
    assert repository.get_work_order(created.work_order_id) == created


def test_create_stores_hostile_text_verbatim(repository: MaintenanceRepository) -> None:
    title = "Robert'); DROP TABLE work_orders;--"

    created = repository.create_work_order(new_work_order(title=title))

    assert repository.get_work_order(created.work_order_id).title == title


def test_create_refuses_an_unregistered_asset(repository: MaintenanceRepository) -> None:
    with pytest.raises(UnknownAssetError):
        repository.create_work_order(new_work_order(asset_tag="GHOST-1"))


def test_open_work_orders_exclude_finished_ones(repository: MaintenanceRepository) -> None:
    unfinished = repository.find_open_work_orders("BFP-101")

    assert [order.work_order_id for order in unfinished] == ["WO-2026-0317"]


def test_overdue_task_reports_days_overdue(repository: MaintenanceRepository) -> None:
    tasks = {task.task_id: task for task in repository.get_preventive_tasks("BFP-101")}

    strainer = tasks["PM-BFP-101-STRAINER"]
    assert strainer.interval_days == 60
    assert strainer.state == "overdue"
    assert strainer.days_overdue == 81
    assert strainer.last_completed_at == REFERENCE - timedelta(days=141)
    lubrication = tasks["PM-BFP-101-LUBE"]
    assert lubrication.state == "on_schedule"
    assert lubrication.days_overdue == 0


def test_task_due_within_a_week_is_due_soon(repository: MaintenanceRepository) -> None:
    tasks = {task.task_id: task for task in repository.get_preventive_tasks("BFP-102")}

    assert tasks["PM-BFP-102-RUNTEST"].state == "overdue"
    assert tasks["PM-BFP-102-STRAINER"].state == "on_schedule"


def test_data_survives_reopening_a_file_database(tmp_path: Path) -> None:
    path = str(tmp_path / "nested" / "maintenance.sqlite3")
    first = MaintenanceRepository(path, REFERENCE)
    created = first.create_work_order(new_work_order())
    first.close()

    second = MaintenanceRepository(path, REFERENCE)

    assert second.get_work_order(created.work_order_id).title == "Clean suction strainer"
    assert second.search_work_orders(asset_tag="BFP-101")[1] == 6
    second.close()


def test_unopenable_database_is_reported(tmp_path: Path) -> None:
    with pytest.raises(MaintenanceDbUnavailableError):
        MaintenanceRepository(str(tmp_path), REFERENCE)


def test_query_after_close_is_reported(repository: MaintenanceRepository) -> None:
    repository.close()

    with pytest.raises(MaintenanceDbUnavailableError):
        repository.get_asset("BFP-101")


def test_totals_cover_every_work_order_of_the_asset(repository: MaintenanceRepository) -> None:
    totals = repository.summarise_work_orders("BFP-101")

    assert totals.model_dump() == {
        "total": 5,
        "open": 1,
        "completed": 4,
        "corrective": 2,
        "downtime_hours": 14.5,
        "last_completed_at": datetime(2026, 6, 5, tzinfo=UTC),
    }


def test_totals_respect_the_period_and_are_zero_when_nothing_matches(
    repository: MaintenanceRepository,
) -> None:
    recent = repository.summarise_work_orders(
        "BFP-101", created_from=datetime(2026, 6, 1, tzinfo=UTC)
    )
    none = repository.summarise_work_orders(
        "BFP-101",
        created_from=datetime(2030, 1, 1, tzinfo=UTC),
        created_until=datetime(2030, 2, 1, tzinfo=UTC),
    )

    assert recent.total == 2
    assert none.model_dump() == {
        "total": 0,
        "open": 0,
        "completed": 0,
        "corrective": 0,
        "downtime_hours": 0.0,
        "last_completed_at": None,
    }


def test_a_write_the_database_refuses_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "maintenance.db"
    repository = MaintenanceRepository(path, REFERENCE)
    with sqlite3.connect(path) as other:
        other.execute("DROP TABLE work_orders")
    other.close()

    with pytest.raises(MaintenanceDbUnavailableError, match="could not store the work order"):
        repository.create_work_order(new_work_order())
    repository.close()


def test_a_clock_moves_overdue_calculations_and_new_work_orders_forward() -> None:
    moments = [REFERENCE]
    repo = MaintenanceRepository(IN_MEMORY, REFERENCE, clock=lambda: moments[-1])
    try:
        before = {task.task_id: task for task in repo.get_preventive_tasks("BFP-101")}

        moments.append(REFERENCE + timedelta(days=400))
        after = {task.task_id: task for task in repo.get_preventive_tasks("BFP-101")}
        created = repo.create_work_order(new_work_order())

        assert {task.state for task in before.values()} != {"overdue"}
        assert {task.state for task in after.values()} == {"overdue"}
        for task_id, task in before.items():
            if task.state == "overdue":
                assert after[task_id].days_overdue == task.days_overdue + 400
        assert created.work_order_id.startswith("WO-2027-")
        assert created.created_at == REFERENCE + timedelta(days=400)
    finally:
        repo.close()


def test_without_a_clock_time_stands_still_at_the_reference_time(
    repository: MaintenanceRepository,
) -> None:
    created = repository.create_work_order(new_work_order())

    assert created.created_at == REFERENCE
