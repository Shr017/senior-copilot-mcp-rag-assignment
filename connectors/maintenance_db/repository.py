"""Queries against the maintenance database.

Two rules keep every statement safe from SQL injection:

* Values always travel as bound parameters, never inside the SQL text.
* The only parts of a statement that vary, the sort column and direction, are
  looked up in fixed tables. Caller input selects an entry; it is never copied
  into the statement.

SQLite calls are short and local, so the repository is synchronous and
guarded by one lock. Asynchronous callers run it in a worker thread.
"""

import sqlite3
import threading
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from connectors.maintenance_db.errors import (
    MaintenanceDbUnavailableError,
    UnknownAssetError,
    UnknownWorkOrderError,
)
from connectors.maintenance_db.models import (
    OPEN_STATUSES,
    MaintainedAsset,
    NewWorkOrder,
    PreventiveTask,
    TaskState,
    WorkOrder,
    WorkOrderTotals,
    WorkPriority,
    WorkStatus,
    WorkType,
)
from connectors.maintenance_db.schema import create_schema
from connectors.maintenance_db.seed import seed_database, work_order_id
from opskit.timeutil import parse_iso, to_iso

type WorkOrderSortField = Literal["created_at", "completed_at", "priority", "status"]
type SortOrder = Literal["asc", "desc"]

IN_MEMORY = ":memory:"
DUE_SOON_DAYS = 7
_SECONDS_PER_DAY = 86_400

_SORT_COLUMNS: dict[str, str] = {
    "created_at": "w.created_at",
    "completed_at": "w.completed_at",
    "status": "w.status",
    "priority": (
        "CASE w.priority WHEN 'emergency' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"
    ),
}
_SORT_DIRECTIONS: dict[str, str] = {"asc": "ASC", "desc": "DESC"}

_WORK_ORDER_COLUMNS = """
    w.work_order_id, w.asset_tag, a.asset_name, w.title, w.description, w.work_type,
    w.priority, w.status, w.requested_by, w.assigned_to, w.created_at, w.scheduled_for,
    w.completed_at, w.findings, w.actions_taken, w.downtime_hours, w.source_alarm_id
"""
_WORK_ORDER_FROM = "FROM work_orders w JOIN assets a ON a.asset_tag = w.asset_tag"
_LIKE_ESCAPE = "\\"


type Clock = Callable[[], datetime]
"""Returns the current time in UTC."""


class MaintenanceRepository:
    """Read and write access to work orders and preventive tasks."""

    def __init__(
        self, database_path: str, reference_time: datetime, *, clock: Clock | None = None
    ) -> None:
        """Open the database, create the schema and seed it when empty.

        Args:
            database_path: A file path, or ``:memory:`` for a private database.
            reference_time: The maintenance system's notion of "now" when the
                repository is opened. The seed history is laid out relative
                to it.
            clock: Returns the current time for overdue calculations and new
                work orders. Without one, time stands still at
                ``reference_time``, which makes a demonstration repeatable.

        Raises:
            MaintenanceDbUnavailableError: If the database cannot be opened.
        """
        self._clock: Clock = clock if clock is not None else (lambda: reference_time)
        self._lock = threading.Lock()
        try:
            if database_path != IN_MEMORY:
                Path(database_path).parent.mkdir(parents=True, exist_ok=True)
            self._connection = sqlite3.connect(database_path, check_same_thread=False)
            self._connection.row_factory = sqlite3.Row
            create_schema(self._connection)
            seed_database(self._connection, reference_time)
        except (sqlite3.Error, OSError) as error:
            raise MaintenanceDbUnavailableError(
                "The maintenance database could not be opened."
            ) from error

    def close(self) -> None:
        """Close the database connection."""
        with self._lock:
            self._connection.close()

    # --- assets -------------------------------------------------------------

    def get_asset(self, asset_tag: str) -> MaintainedAsset:
        """Return the asset registered under ``asset_tag``.

        Raises:
            UnknownAssetError: If no such asset is registered.
        """
        rows = self._query(
            "SELECT asset_tag, asset_name, site, unit FROM assets WHERE asset_tag = ?",
            (asset_tag,),
        )
        if not rows:
            raise UnknownAssetError(asset_tag)
        return MaintainedAsset(**dict(rows[0]))

    # --- work orders --------------------------------------------------------

    def get_work_order(self, identifier: str) -> WorkOrder:
        """Return one work order.

        Raises:
            UnknownWorkOrderError: If no such work order exists.
        """
        rows = self._query(
            f"SELECT {_WORK_ORDER_COLUMNS} {_WORK_ORDER_FROM} WHERE w.work_order_id = ?",
            (identifier,),
        )
        if not rows:
            raise UnknownWorkOrderError(identifier)
        return _to_work_order(rows[0])

    def search_work_orders(
        self,
        *,
        asset_tag: str | None = None,
        statuses: Sequence[WorkStatus] | None = None,
        priorities: Sequence[WorkPriority] | None = None,
        work_types: Sequence[WorkType] | None = None,
        text: str | None = None,
        created_from: datetime | None = None,
        created_until: datetime | None = None,
        sort_by: WorkOrderSortField = "created_at",
        sort_order: SortOrder = "desc",
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[WorkOrder], int]:
        """Return the matching work orders and the total number of matches."""
        conditions: list[str] = []
        parameters: list[Any] = []
        if asset_tag is not None:
            conditions.append("w.asset_tag = ?")
            parameters.append(asset_tag)
        for column, values in (
            ("w.status", statuses),
            ("w.priority", priorities),
            ("w.work_type", work_types),
        ):
            if values:
                conditions.append(f"{column} IN ({', '.join('?' for _ in values)})")
                parameters.extend(values)
        if text:
            pattern = f"%{_escape_like(text)}%"
            conditions.append(
                "(w.title LIKE ? ESCAPE '\\' OR w.description LIKE ? ESCAPE '\\' "
                "OR w.findings LIKE ? ESCAPE '\\' OR w.actions_taken LIKE ? ESCAPE '\\')"
            )
            parameters.extend([pattern] * 4)
        if created_from is not None:
            conditions.append("w.created_at >= ?")
            parameters.append(to_iso(created_from))
        if created_until is not None:
            conditions.append("w.created_at < ?")
            parameters.append(to_iso(created_until))

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        order = f"{_SORT_COLUMNS[sort_by]} {_SORT_DIRECTIONS[sort_order]}, w.work_order_id DESC"
        total = self._query(
            f"SELECT COUNT(*) AS total {_WORK_ORDER_FROM} {where}",
            parameters,
        )[0]["total"]
        rows = self._query(
            f"SELECT {_WORK_ORDER_COLUMNS} {_WORK_ORDER_FROM} {where} "
            f"ORDER BY {order} LIMIT ? OFFSET ?",
            [*parameters, limit, offset],
        )
        return [_to_work_order(row) for row in rows], int(total)

    def summarise_work_orders(
        self,
        asset_tag: str,
        *,
        created_from: datetime | None = None,
        created_until: datetime | None = None,
    ) -> WorkOrderTotals:
        """Return figures over every work order of an asset created in the period."""
        conditions = ["asset_tag = ?"]
        parameters: list[Any] = [asset_tag]
        if created_from is not None:
            conditions.append("created_at >= ?")
            parameters.append(to_iso(created_from))
        if created_until is not None:
            conditions.append("created_at < ?")
            parameters.append(to_iso(created_until))
        open_marks = ", ".join("?" for _ in OPEN_STATUSES)
        row = self._query(
            f"""
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(status IN ({open_marks})), 0) AS open,
                   COALESCE(SUM(status = 'completed'), 0) AS completed,
                   COALESCE(SUM(work_type = 'corrective'), 0) AS corrective,
                   COALESCE(SUM(downtime_hours), 0.0) AS downtime_hours,
                   MAX(CASE WHEN status = 'completed' THEN completed_at END) AS last_completed_at
            FROM work_orders
            WHERE {" AND ".join(conditions)}
            """,  # noqa: S608 - only fixed column names and placeholders are interpolated
            [*OPEN_STATUSES, *parameters],
        )[0]
        last_completed = row["last_completed_at"]
        return WorkOrderTotals(
            total=int(row["total"]),
            open=int(row["open"]),
            completed=int(row["completed"]),
            corrective=int(row["corrective"]),
            downtime_hours=round(float(row["downtime_hours"]), 2),
            last_completed_at=parse_iso(last_completed) if last_completed else None,
        )

    def create_work_order(self, new: NewWorkOrder) -> WorkOrder:
        """Store a new work order with status ``open`` and return it.

        The next identifier is derived and the row inserted inside one
        transaction, under the repository lock, so two concurrent requests
        cannot be given the same identifier.

        Raises:
            UnknownAssetError: If the asset tag is not registered.
        """
        self.get_asset(new.asset_tag)
        created_at = self._clock()
        year = created_at.year
        prefix = f"WO-{year}-"
        try:
            with self._lock, self._connection:
                row = self._connection.execute(
                    "SELECT MAX(CAST(SUBSTR(work_order_id, ?) AS INTEGER)) AS highest "
                    "FROM work_orders WHERE work_order_id LIKE ?",
                    (len(prefix) + 1, f"{prefix}%"),
                ).fetchone()
                identifier = work_order_id(year, int(row["highest"] or 0) + 1)
                self._connection.execute(
                    """
                    INSERT INTO work_orders (
                        work_order_id, asset_tag, title, description, work_type, priority, status,
                        requested_by, created_at, source_alarm_id
                    ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)
                    """,
                    (
                        identifier,
                        new.asset_tag,
                        new.title,
                        new.description,
                        new.work_type,
                        new.priority,
                        new.requested_by,
                        to_iso(created_at),
                        new.source_alarm_id,
                    ),
                )
        except sqlite3.Error as error:
            raise MaintenanceDbUnavailableError(
                "The maintenance database could not store the work order."
            ) from error
        return self.get_work_order(identifier)

    def find_open_work_orders(self, asset_tag: str) -> list[WorkOrder]:
        """Return the work orders on an asset that are not yet finished."""
        work_orders, _total = self.search_work_orders(
            asset_tag=asset_tag, statuses=OPEN_STATUSES, limit=50
        )
        return work_orders

    # --- preventive tasks ---------------------------------------------------

    def get_preventive_tasks(self, asset_tag: str) -> list[PreventiveTask]:
        """Return the recurring tasks of an asset, most overdue first."""
        rows = self._query(
            "SELECT task_id, asset_tag, task_name, interval_days, last_completed_at, next_due_at "
            "FROM preventive_tasks WHERE asset_tag = ? ORDER BY next_due_at ASC",
            (asset_tag,),
        )
        return [self._to_task(row) for row in rows]

    # --- internals ----------------------------------------------------------

    def _query(self, statement: str, parameters: Sequence[Any]) -> list[sqlite3.Row]:
        try:
            with self._lock:
                return self._connection.execute(statement, tuple(parameters)).fetchall()
        except sqlite3.Error as error:
            raise MaintenanceDbUnavailableError("The maintenance database query failed.") from error

    def _to_task(self, row: sqlite3.Row) -> PreventiveTask:
        next_due = parse_iso(row["next_due_at"])
        seconds_overdue = (self._clock() - next_due).total_seconds()
        days_overdue = max(0, int(seconds_overdue // _SECONDS_PER_DAY))
        state: TaskState
        if seconds_overdue > 0:
            state = "overdue"
        elif -seconds_overdue <= DUE_SOON_DAYS * _SECONDS_PER_DAY:
            state = "due_soon"
        else:
            state = "on_schedule"
        return PreventiveTask(
            task_id=row["task_id"],
            asset_tag=row["asset_tag"],
            task_name=row["task_name"],
            interval_days=row["interval_days"],
            last_completed_at=_optional_time(row["last_completed_at"]),
            next_due_at=next_due,
            state=state,
            days_overdue=days_overdue,
        )


def _escape_like(text: str) -> str:
    """Escape the LIKE wildcards so user text is matched literally."""
    return (
        text.replace(_LIKE_ESCAPE, _LIKE_ESCAPE * 2)
        .replace("%", f"{_LIKE_ESCAPE}%")
        .replace("_", f"{_LIKE_ESCAPE}_")
    )


def _optional_time(value: str | None) -> datetime | None:
    return None if value is None else parse_iso(value)


def _to_work_order(row: sqlite3.Row) -> WorkOrder:
    return WorkOrder(
        work_order_id=row["work_order_id"],
        asset_tag=row["asset_tag"],
        asset_name=row["asset_name"],
        title=row["title"],
        description=row["description"],
        work_type=row["work_type"],
        priority=row["priority"],
        status=row["status"],
        requested_by=row["requested_by"],
        assigned_to=row["assigned_to"],
        created_at=parse_iso(row["created_at"]),
        scheduled_for=_optional_time(row["scheduled_for"]),
        completed_at=_optional_time(row["completed_at"]),
        findings=row["findings"],
        actions_taken=row["actions_taken"],
        downtime_hours=row["downtime_hours"],
        source_alarm_id=row["source_alarm_id"],
    )
