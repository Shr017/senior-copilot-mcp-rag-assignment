"""SQLite persistence for runs and approvals.

A run is stored whole, as the JSON of its ``RunRecord``. The record is the
unit that is written and read, it is never queried by its inner fields, and
its shape evolves with the domain models; a document column fits that better
than a set of normalised tables. The columns beside it exist only for the
lookups the application performs.

All statements use bound parameters. The store is synchronous and guarded by
a lock; the asynchronous methods run it in a worker thread.
"""

import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path

import anyio

from copilot.domain.approval import ApprovalRequest
from copilot.domain.record import RunRecord
from opskit.timeutil import to_iso

IN_MEMORY = ":memory:"

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS runs (
        run_id          TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL,
        created_at      TEXT NOT NULL,
        status          TEXT NOT NULL,
        record          TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_runs_conversation ON runs (conversation_id, created_at)",
    """
    CREATE TABLE IF NOT EXISTS approvals (
        approval_id TEXT PRIMARY KEY,
        run_id      TEXT NOT NULL,
        status      TEXT NOT NULL,
        record      TEXT NOT NULL
    )
    """,
)


class CopilotStore:
    """Stores run records and approval requests."""

    def __init__(self, database_path: str) -> None:
        if database_path != IN_MEMORY:
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(database_path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._connection:
            for statement in _SCHEMA:
                self._connection.execute(statement)

    def close(self) -> None:
        """Close the database connection."""
        with self._lock:
            self._connection.close()

    # --- runs ---------------------------------------------------------------

    async def save_run(self, record: RunRecord) -> None:
        """Insert the run, or replace it when it was stored before."""

        def write() -> None:
            with self._lock, self._connection:
                self._connection.execute(
                    """
                    INSERT INTO runs (run_id, conversation_id, created_at, status, record)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (run_id) DO UPDATE SET status = excluded.status,
                                                       record = excluded.record
                    """,
                    (
                        record.run_id,
                        record.conversation_id,
                        to_iso(record.created_at),
                        record.status,
                        record.model_dump_json(),
                    ),
                )

        await _in_thread(write)

    async def get_run(self, run_id: str) -> RunRecord | None:
        """Return the run, or None when it does not exist."""

        def read() -> RunRecord | None:
            with self._lock:
                row = self._connection.execute(
                    "SELECT record FROM runs WHERE run_id = ?", (run_id,)
                ).fetchone()
            return RunRecord.model_validate_json(row[0]) if row else None

        return await _in_thread(read)

    async def list_runs(self, conversation_id: str) -> list[RunRecord]:
        """Return the runs of a conversation, oldest first."""

        def read() -> list[RunRecord]:
            with self._lock:
                rows = self._connection.execute(
                    "SELECT record FROM runs WHERE conversation_id = ? "
                    "ORDER BY created_at ASC, rowid ASC",
                    (conversation_id,),
                ).fetchall()
            return [RunRecord.model_validate_json(row[0]) for row in rows]

        return await _in_thread(read)

    # --- approvals ----------------------------------------------------------

    async def save_approval(self, approval: ApprovalRequest) -> None:
        """Insert the approval, or replace it when it was stored before."""

        def write() -> None:
            with self._lock, self._connection:
                self._connection.execute(
                    """
                    INSERT INTO approvals (approval_id, run_id, status, record)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (approval_id) DO UPDATE SET status = excluded.status,
                                                            record = excluded.record
                    """,
                    (
                        approval.approval_id,
                        approval.run_id,
                        approval.status,
                        approval.model_dump_json(),
                    ),
                )

        await _in_thread(write)

    async def get_approval(self, approval_id: str) -> ApprovalRequest | None:
        """Return the approval, or None when it does not exist."""

        def read() -> ApprovalRequest | None:
            with self._lock:
                row = self._connection.execute(
                    "SELECT record FROM approvals WHERE approval_id = ?", (approval_id,)
                ).fetchone()
            return ApprovalRequest.model_validate_json(row[0]) if row else None

        return await _in_thread(read)

    async def list_approvals(self, run_id: str) -> list[ApprovalRequest]:
        """Return the approvals requested by a run, in the order they were requested."""

        def read() -> list[ApprovalRequest]:
            with self._lock:
                rows = self._connection.execute(
                    "SELECT record FROM approvals WHERE run_id = ? ORDER BY rowid", (run_id,)
                ).fetchall()
            return [ApprovalRequest.model_validate_json(row[0]) for row in rows]

        return await _in_thread(read)


async def _in_thread[ResultT](operation: Callable[[], ResultT]) -> ResultT:
    return await anyio.to_thread.run_sync(operation)
