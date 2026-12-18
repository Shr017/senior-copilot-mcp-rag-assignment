"""Schema of the maintenance database.

The CHECK constraints repeat the vocabularies of ``models`` so that the
database itself refuses values the application would not understand.
"""

import sqlite3

SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS assets (
        asset_tag  TEXT PRIMARY KEY,
        asset_name TEXT NOT NULL,
        site       TEXT NOT NULL,
        unit       TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS work_orders (
        work_order_id   TEXT PRIMARY KEY,
        asset_tag       TEXT NOT NULL REFERENCES assets (asset_tag),
        title           TEXT NOT NULL,
        description     TEXT NOT NULL,
        work_type       TEXT NOT NULL
            CHECK (work_type IN ('corrective', 'preventive', 'predictive', 'inspection')),
        priority        TEXT NOT NULL
            CHECK (priority IN ('emergency', 'high', 'medium', 'low')),
        status          TEXT NOT NULL
            CHECK (status IN ('open', 'in_progress', 'on_hold', 'completed', 'cancelled')),
        requested_by    TEXT NOT NULL,
        assigned_to     TEXT,
        created_at      TEXT NOT NULL,
        scheduled_for   TEXT,
        completed_at    TEXT,
        findings        TEXT,
        actions_taken   TEXT,
        downtime_hours  REAL,
        source_alarm_id TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_work_orders_asset ON work_orders (asset_tag, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_work_orders_status ON work_orders (status)",
    """
    CREATE TABLE IF NOT EXISTS preventive_tasks (
        task_id           TEXT PRIMARY KEY,
        asset_tag         TEXT NOT NULL REFERENCES assets (asset_tag),
        task_name         TEXT NOT NULL,
        interval_days     INTEGER NOT NULL CHECK (interval_days > 0),
        last_completed_at TEXT,
        next_due_at       TEXT NOT NULL
    )
    """,
)


def create_schema(connection: sqlite3.Connection) -> None:
    """Create every table and index that does not exist yet."""
    with connection:
        connection.execute("PRAGMA foreign_keys = ON")
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)
