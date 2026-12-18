"""The catalogue of KPIs this service can compute, with their definitions.

Clients read the catalogue to learn what a KPI means before quoting it. The
formulas here describe the functions in ``summary`` and ``calculations``.
"""

from dataclasses import dataclass
from typing import Final

ALARM_PHILOSOPHY: Final = "Alarm philosophy APH-001"
OPERATOR_GUIDELINE: Final = "Operator guideline OPG-ALM-003"
ENGINEERING_STANDARD: Final = "Engineering standard ENG-STD-010"


@dataclass(frozen=True, slots=True)
class KpiDefinition:
    """What one KPI measures and how it is computed.

    ``target`` is a sentence, because a bare number would not say whether the
    KPI should stay above or below it. It is ``None`` for KPIs without an
    agreed target.
    """

    name: str
    display_name: str
    description: str
    formula: str
    unit: str
    target: str | None
    source: str


KPI_DEFINITIONS: Final[tuple[KpiDefinition, ...]] = (
    KpiDefinition(
        name="alarm_count",
        display_name="Alarm count",
        description="Number of alarm occurrences that started in the time range.",
        formula="count(alarms)",
        unit="alarms",
        target=None,
        source=ALARM_PHILOSOPHY,
    ),
    KpiDefinition(
        name="recurring_rate",
        display_name="Recurring alarm rate",
        description=(
            "Share of occurrences that repeat an alarm already seen on the same asset "
            "within the selection."
        ),
        formula="100 * (count(alarms) - count(distinct asset and alarm name)) / count(alarms)",
        unit="percent",
        target=None,
        source=ENGINEERING_STANDARD,
    ),
    KpiDefinition(
        name="avg_ack_delay",
        display_name="Average acknowledgement delay",
        description="Mean time from annunciation to acknowledgement of acknowledged alarms.",
        formula="mean(acknowledged_time - start_time)",
        unit="seconds",
        target="At most 120 s critical, 300 s high, 600 s medium, 1800 s low.",
        source=OPERATOR_GUIDELINE,
    ),
    KpiDefinition(
        name="critical_count",
        display_name="Critical alarm count",
        description="Number of alarm occurrences of critical severity.",
        formula="count(alarms where severity = critical)",
        unit="alarms",
        target=None,
        source=ALARM_PHILOSOPHY,
    ),
    KpiDefinition(
        name="suppression_candidate_rate",
        display_name="Suppression candidate rate",
        description=(
            "Share of occurrences that were chattering (cleared in under 60 s) or stale "
            "(standing for 180 minutes or more)."
        ),
        formula="100 * count(chattering or stale alarms) / count(alarms)",
        unit="percent",
        target=None,
        source=ENGINEERING_STANDARD,
    ),
    KpiDefinition(
        name="active_count",
        display_name="Active alarm count",
        description="Number of alarms that are neither acknowledged nor cleared.",
        formula="count(alarms where status = active)",
        unit="alarms",
        target=None,
        source=ALARM_PHILOSOPHY,
    ),
    KpiDefinition(
        name="avg_duration",
        display_name="Average alarm duration",
        description="Mean time from annunciation to return to normal of cleared alarms.",
        formula="mean(cleared_time - start_time)",
        unit="seconds",
        target=None,
        source=ALARM_PHILOSOPHY,
    ),
    KpiDefinition(
        name="alarm_flood_index",
        display_name="Alarm flood index",
        description=(
            "Share of the period spent in alarm flood. A flood is 10 or more alarms "
            "within a rolling 10 minute window."
        ),
        formula="100 * total flood duration / period duration",
        unit="percent",
        target="At most 1 percent of the period in flood.",
        source=ALARM_PHILOSOPHY,
    ),
    KpiDefinition(
        name="critical_alarm_density",
        display_name="Critical alarm density",
        description="Critical-severity alarms per day over the period.",
        formula="count(alarms where severity = critical) / period in days",
        unit="critical alarms per day",
        target=None,
        source=ALARM_PHILOSOPHY,
    ),
    KpiDefinition(
        name="operator_response_efficiency",
        display_name="Operator response efficiency",
        description=(
            "Share of alarms acknowledged within the target for their severity. Alarms "
            "that cleared before anyone acknowledged them are not judged; unacknowledged "
            "alarms standing longer than their target count as missed."
        ),
        formula="100 * count(alarms acknowledged within target) / count(alarms judged)",
        unit="percent",
        target="At least 90 percent; below 80 percent needs shift supervisor review.",
        source=OPERATOR_GUIDELINE,
    ),
    KpiDefinition(
        name="nuisance_alarm_score",
        display_name="Nuisance alarm score",
        description=(
            "Share of occurrences that were chattering (cleared in under 60 s) or stale "
            "(standing for 180 minutes or more)."
        ),
        formula="100 * count(chattering or stale alarms) / count(alarms)",
        unit="percent",
        target=None,
        source=ENGINEERING_STANDARD,
    ),
)
