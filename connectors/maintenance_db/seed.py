"""Seed data for the maintenance database.

The maintenance system is a candidate-built mock, so it needs a history to
query. Dates are stored as offsets in days before a reference time, which is
the same reference time the Alarm API simulator uses. Maintenance records and
alarm records therefore always line up, whichever reference time is chosen.

The history of Boiler Feed Pump 101 tells one consistent story: the suction
strainer was last cleaned long ago, a bearing was replaced, and a vibration
survey pointed back at the strainer.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from opskit.timeutil import to_iso


@dataclass(frozen=True, slots=True)
class _WorkOrderSeed:
    number: int
    asset_tag: str
    title: str
    description: str
    work_type: str
    priority: str
    status: str
    created_days_ago: int
    completed_days_ago: int | None = None
    assigned_to: str | None = None
    findings: str | None = None
    actions_taken: str | None = None
    downtime_hours: float | None = None
    requested_by: str = "operations"


@dataclass(frozen=True, slots=True)
class _TaskSeed:
    task_id: str
    asset_tag: str
    task_name: str
    interval_days: int
    last_completed_days_ago: int


ASSETS: tuple[tuple[str, str, str, str], ...] = (
    ("BFP-101", "Boiler Feed Pump 101", "NorthPlant", "Unit 1"),
    ("BFP-102", "Boiler Feed Pump 102", "NorthPlant", "Unit 1"),
    ("DA-110", "Deaerator 110", "NorthPlant", "Unit 1"),
    ("FCV-115", "Feedwater Control Valve 115", "NorthPlant", "Unit 1"),
    ("TK-105", "Storage Tank 105", "NorthPlant", "Unit 1"),
    ("BLR-200", "Boiler 2", "NorthPlant", "Unit 2"),
    ("FDF-210", "Forced Draft Fan 210", "NorthPlant", "Unit 2"),
    ("AC-201", "Air Compressor 201", "NorthPlant", "Unit 2"),
    ("IAC-202", "Instrument Air Compressor 202", "NorthPlant", "Unit 2"),
    ("ST-220", "Steam Turbine 220", "NorthPlant", "Unit 2"),
    ("PGC-301", "Process Gas Compressor 301", "SouthPlant", "Unit 3"),
    ("RX-310", "Reactor 310", "SouthPlant", "Unit 3"),
    ("HX-320", "Heat Exchanger 320", "SouthPlant", "Unit 3"),
    ("RGC-302", "Recycle Gas Compressor 302", "SouthPlant", "Unit 3"),
    ("DC-401", "Distillation Column 401", "SouthPlant", "Unit 4"),
    ("RD-402", "Reflux Drum 402", "SouthPlant", "Unit 4"),
    ("RB-410", "Reboiler 410", "SouthPlant", "Unit 4"),
    ("PP-420", "Product Pump 420", "SouthPlant", "Unit 4"),
    ("CTM-501", "Cooling Tower Fan Motor 501", "EastRefinery", "Unit 5"),
    ("CPM-502", "Crude Charge Pump Motor 502", "EastRefinery", "Unit 5"),
    ("CDM-503", "Conveyor Drive Motor 503", "EastRefinery", "Unit 5"),
    ("CCP-510", "Crude Charge Pump 510", "EastRefinery", "Unit 5"),
    ("DS-520", "Desalter 520", "EastRefinery", "Unit 5"),
    ("FKD-530", "Flare Knockout Drum 530", "EastRefinery", "Unit 5"),
)

_WORK_ORDERS: tuple[_WorkOrderSeed, ...] = (
    _WorkOrderSeed(
        112,
        "BFP-101",
        "Suction strainer cleaning",
        "Scheduled cleaning of the BFP-101 suction strainer.",
        "preventive",
        "medium",
        "completed",
        created_days_ago=145,
        completed_days_ago=141,
        assigned_to="mech-team-a",
        findings="Moderate fouling with scale and gasket debris. Differential pressure "
        "before cleaning 0.42 bar.",
        actions_taken="Strainer basket removed, cleaned and refitted. Differential pressure "
        "after cleaning 0.08 bar.",
        downtime_hours=3.5,
        requested_by="maintenance-planning",
    ),
    _WorkOrderSeed(
        190,
        "BFP-101",
        "Mechanical seal inspection",
        "Inspect mechanical seal after a seal leak alarm.",
        "inspection",
        "high",
        "completed",
        created_days_ago=103,
        completed_days_ago=101,
        assigned_to="mech-team-b",
        findings="Minor weep at the drive-end seal faces. Seal flush flow low.",
        actions_taken="Seal flush line cleared and flow restored. No seal replacement required.",
        downtime_hours=2.0,
    ),
    _WorkOrderSeed(
        231,
        "BFP-101",
        "Replace drive-end bearing",
        "High bearing temperature alarms recurring on the drive-end bearing.",
        "corrective",
        "high",
        "completed",
        created_days_ago=77,
        completed_days_ago=74,
        assigned_to="mech-team-a",
        findings="Bearing outer race pitted. Damage pattern consistent with sustained "
        "vibration rather than lubrication failure.",
        actions_taken="Drive-end bearing replaced and regreased. Laser alignment check "
        "deferred to the next outage window.",
        downtime_hours=9.0,
    ),
    _WorkOrderSeed(
        298,
        "BFP-101",
        "Vibration analysis survey",
        "Condition monitoring survey following repeated high vibration alarms.",
        "predictive",
        "medium",
        "completed",
        created_days_ago=29,
        completed_days_ago=26,
        assigned_to="reliability",
        findings="Broadband high-frequency vibration with a cavitation signature at reduced "
        "suction pressure. Overall velocity 7.8 mm/s at the pump drive end.",
        actions_taken="Recommended inspection and cleaning of the suction strainer and a "
        "check of deaerator level control. No work performed on the pump.",
        downtime_hours=0.0,
        requested_by="reliability",
    ),
    _WorkOrderSeed(
        317,
        "BFP-101",
        "Laser alignment check after bearing replacement",
        "Alignment check deferred from the bearing replacement work order.",
        "corrective",
        "medium",
        "on_hold",
        created_days_ago=19,
        assigned_to="mech-team-a",
        findings="Waiting for an outage window; standby pump BFP-102 must be proven first.",
        requested_by="maintenance-planning",
    ),
    _WorkOrderSeed(
        205,
        "BFP-102",
        "Standby pump run test",
        "Monthly proof run of the standby boiler feed pump.",
        "preventive",
        "low",
        "completed",
        created_days_ago=35,
        completed_days_ago=34,
        assigned_to="operations",
        findings="Pump started on demand and held discharge pressure for 30 minutes.",
        actions_taken="No action required.",
        downtime_hours=0.0,
        requested_by="maintenance-planning",
    ),
    _WorkOrderSeed(
        264,
        "DA-110",
        "Deaerator level transmitter calibration",
        "Level indication drifting against the gauge glass.",
        "corrective",
        "medium",
        "completed",
        created_days_ago=52,
        completed_days_ago=50,
        assigned_to="instrument-team",
        findings="Transmitter reading 6 percent high. Level controller tuning sluggish.",
        actions_taken="Transmitter recalibrated. Controller retune requested separately.",
        downtime_hours=1.0,
    ),
    _WorkOrderSeed(
        322,
        "DA-110",
        "Retune deaerator level controller",
        "Level swings during load changes reduce suction head for the feed pumps.",
        "corrective",
        "medium",
        "open",
        created_days_ago=12,
        requested_by="process-engineering",
    ),
    _WorkOrderSeed(
        276,
        "TK-105",
        "Replace level transmitter",
        "Level transmitter fault alarm standing on Storage Tank 105.",
        "corrective",
        "low",
        "open",
        created_days_ago=41,
        assigned_to="instrument-team",
        findings="Spare transmitter on order.",
    ),
    _WorkOrderSeed(
        288,
        "FCV-115",
        "Valve positioner overhaul",
        "Valve position deviation alarm standing on FCV-115.",
        "corrective",
        "medium",
        "in_progress",
        created_days_ago=33,
        assigned_to="instrument-team",
        findings="Positioner feedback linkage worn.",
    ),
    _WorkOrderSeed(
        301,
        "BLR-200",
        "Post-trip boiler inspection",
        "Inspection following the Boiler 2 trip and the alarm flood in Unit 2.",
        "inspection",
        "high",
        "completed",
        created_days_ago=20,
        completed_days_ago=18,
        assigned_to="boiler-team",
        findings="Trip initiated by low drum level after a feedwater control upset. No tube "
        "damage found.",
        actions_taken="Drum level trip logic tested. Boiler returned to service.",
        downtime_hours=14.0,
    ),
    _WorkOrderSeed(
        244,
        "PGC-301",
        "Anti-surge valve stroke test",
        "Surge detected alarms recurring on the process gas compressor.",
        "corrective",
        "high",
        "completed",
        created_days_ago=64,
        completed_days_ago=62,
        assigned_to="rotating-team",
        findings="Anti-surge valve slow to open, 4.2 seconds against a 2 second requirement.",
        actions_taken="Actuator volume booster replaced. Stroke time 1.6 seconds after repair.",
        downtime_hours=6.0,
    ),
    _WorkOrderSeed(
        309,
        "RGC-302",
        "Discharge cooler cleaning",
        "High discharge temperature alarms on the recycle gas compressor.",
        "corrective",
        "medium",
        "open",
        created_days_ago=15,
        assigned_to="rotating-team",
    ),
    _WorkOrderSeed(
        255,
        "RD-402",
        "High level switch investigation",
        "High level switch on Reflux Drum 402 chattering.",
        "corrective",
        "low",
        "completed",
        created_days_ago=58,
        completed_days_ago=57,
        assigned_to="instrument-team",
        findings="Switch mounted at normal operating level; trips on surface turbulence.",
        actions_taken="No hardware fault. Raised for alarm rationalization: add an on-delay "
        "and a deadband.",
        downtime_hours=0.0,
    ),
    _WorkOrderSeed(
        283,
        "CPM-502",
        "Motor winding temperature investigation",
        "High winding temperature alarms on the crude charge pump motor.",
        "corrective",
        "high",
        "completed",
        created_days_ago=38,
        completed_days_ago=36,
        assigned_to="electrical-team",
        findings="Cooling air filter blocked. Winding insulation resistance acceptable.",
        actions_taken="Filter replaced and cooling ducts cleaned.",
        downtime_hours=4.0,
    ),
    _WorkOrderSeed(
        314,
        "CTM-501",
        "Fan motor bearing regrease",
        "Bearing vibration high alarm on the cooling tower fan motor.",
        "preventive",
        "medium",
        "in_progress",
        created_days_ago=9,
        assigned_to="electrical-team",
    ),
    _WorkOrderSeed(
        270,
        "CDM-503",
        "Emergency stop circuit test",
        "Emergency stop activated without operator action.",
        "inspection",
        "high",
        "completed",
        created_days_ago=47,
        completed_days_ago=46,
        assigned_to="electrical-team",
        findings="Pull-cord switch contact corroded.",
        actions_taken="Switch replaced and circuit proof tested.",
        downtime_hours=3.0,
    ),
)

_TASKS: tuple[_TaskSeed, ...] = (
    _TaskSeed("PM-BFP-101-STRAINER", "BFP-101", "Suction strainer cleaning", 60, 141),
    _TaskSeed("PM-BFP-101-LUBE", "BFP-101", "Bearing lubrication", 90, 74),
    _TaskSeed("PM-BFP-102-STRAINER", "BFP-102", "Suction strainer cleaning", 60, 48),
    _TaskSeed("PM-BFP-102-RUNTEST", "BFP-102", "Standby pump run test", 30, 34),
    _TaskSeed("PM-PGC-301-ASV", "PGC-301", "Anti-surge valve stroke test", 180, 62),
    _TaskSeed("PM-CPM-502-FILTER", "CPM-502", "Cooling air filter replacement", 90, 36),
    _TaskSeed("PM-CTM-501-LUBE", "CTM-501", "Fan motor bearing lubrication", 60, 71),
)


def is_seeded(connection: sqlite3.Connection) -> bool:
    """Return True when the asset register already holds rows."""
    row = connection.execute("SELECT COUNT(*) FROM assets").fetchone()
    return bool(row[0])


def seed_database(connection: sqlite3.Connection, reference_time: datetime) -> None:
    """Fill an empty database with the asset register and maintenance history.

    Does nothing when the database already holds data, so it is safe to call
    at every start-up.
    """
    if is_seeded(connection):
        return

    def days_ago(days: int | None) -> str | None:
        return None if days is None else to_iso(reference_time - timedelta(days=days))

    with connection:
        connection.executemany(
            "INSERT INTO assets (asset_tag, asset_name, site, unit) VALUES (?, ?, ?, ?)", ASSETS
        )
        connection.executemany(
            """
            INSERT INTO work_orders (
                work_order_id, asset_tag, title, description, work_type, priority, status,
                requested_by, assigned_to, created_at, scheduled_for, completed_at, findings,
                actions_taken, downtime_hours, source_alarm_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, NULL)
            """,
            [
                (
                    work_order_id(reference_time.year, seed.number),
                    seed.asset_tag,
                    seed.title,
                    seed.description,
                    seed.work_type,
                    seed.priority,
                    seed.status,
                    seed.requested_by,
                    seed.assigned_to,
                    days_ago(seed.created_days_ago),
                    days_ago(seed.completed_days_ago),
                    seed.findings,
                    seed.actions_taken,
                    seed.downtime_hours,
                )
                for seed in _WORK_ORDERS
            ],
        )
        connection.executemany(
            """
            INSERT INTO preventive_tasks (
                task_id, asset_tag, task_name, interval_days, last_completed_at, next_due_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    task.task_id,
                    task.asset_tag,
                    task.task_name,
                    task.interval_days,
                    days_ago(task.last_completed_days_ago),
                    days_ago(task.last_completed_days_ago - task.interval_days),
                )
                for task in _TASKS
            ],
        )


def work_order_id(year: int, number: int) -> str:
    """Format a work order identifier, for example ``WO-2026-0231``."""
    return f"WO-{year}-{number:04d}"
