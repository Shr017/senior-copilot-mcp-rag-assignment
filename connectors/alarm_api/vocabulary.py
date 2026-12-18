"""Closed vocabularies of the Alarm Management API.

Declaring them as ``Literal`` types puts the allowed values into the JSON
Schema of every tool that uses them, so a planning model sees the legal
choices and an invalid value is rejected before any request is sent.
"""

from typing import Literal

type Severity = Literal["low", "medium", "high", "critical"]
type AlarmStatus = Literal["active", "acknowledged", "cleared", "shelved"]
type AlarmType = Literal["process", "safety", "device", "system"]
type AssetType = Literal[
    "pump",
    "compressor",
    "motor",
    "boiler",
    "turbine",
    "valve",
    "vessel",
    "tank",
    "fan",
    "reactor",
    "heat_exchanger",
    "column",
]
type Criticality = Literal["A", "B", "C"]

type AlarmSortField = Literal[
    "start_time", "severity", "priority", "ack_delay_seconds", "duration_seconds"
]
type SortOrder = Literal["asc", "desc"]

type SummaryDimension = Literal[
    "alarm_name", "asset_id", "asset_name", "severity", "alarm_type", "site", "unit", "status"
]
type SummaryKpi = Literal[
    "alarm_count",
    "recurring_rate",
    "avg_ack_delay",
    "critical_count",
    "suppression_candidate_rate",
    "active_count",
    "avg_duration",
]
type TrendBucket = Literal["hourly", "daily", "weekly"]
type TrendMetric = Literal["alarm_count", "avg_ack_delay", "critical_count", "active_count"]
type TrendDirection = Literal["increasing", "decreasing", "stable"]
type CorrelationMethod = Literal["cooccurrence"]
type RationalizationReason = Literal["recurring", "stale", "chattering"]
type PriorityBand = Literal["P1", "P2", "P3", "P4"]
type RecommendationCategory = Literal["immediate", "diagnostic", "corrective", "escalation"]
type Likelihood = Literal["high", "medium", "low"]
type CalculationType = Literal[
    "alarm_flood_index",
    "critical_alarm_density",
    "operator_response_efficiency",
    "nuisance_alarm_score",
]
