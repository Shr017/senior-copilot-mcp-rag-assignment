"""Response models for the Alarm Management API.

These are the client's view of the API contract. Unknown fields are ignored,
so the source system can add fields without breaking the client, while a
missing or mistyped required field fails loudly at the boundary instead of
surfacing later as a confusing error. The response ``meta`` object is not
modelled here; the client reads the trace identifier from it separately.
"""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from connectors.alarm_api.vocabulary import (
    AlarmStatus,
    AlarmType,
    AssetType,
    CalculationType,
    Criticality,
    Likelihood,
    PriorityBand,
    RationalizationReason,
    RecommendationCategory,
    Severity,
    TrendDirection,
)


class ResponseModel(BaseModel):
    """Base for response models: tolerate additions, insist on what is declared."""

    model_config = ConfigDict(extra="ignore")


# --- system -----------------------------------------------------------------


class DataWindow(ResponseModel):
    """The period covered by the source system's alarm history."""

    start_time: datetime
    end_time: datetime


class RecordCounts(ResponseModel):
    """How many records the source system holds."""

    assets: int
    alarms: int


class SystemStatus(ResponseModel):
    """Health and clock of the source system."""

    status: str
    service: str
    version: str
    reference_time: datetime = Field(
        description="The source system's notion of 'now'. Relative periods such as "
        "'the last 90 days' are resolved against this time."
    )
    data_window: DataWindow
    counts: RecordCounts


# --- assets -----------------------------------------------------------------


class AssetSummary(ResponseModel):
    """An asset as returned by search."""

    asset_id: str
    asset_name: str
    tag: str = Field(description="Plant tag, the key shared with the maintenance system.")
    asset_type: AssetType
    site: str
    unit: str
    area: str
    criticality: Criticality
    match_score: float


class AssetSearchResult(ResponseModel):
    """Assets matching a search, best match first."""

    query: str
    results: list[AssetSummary]
    total: int
    limit: int


class DesignLimit(ResponseModel):
    """Permitted operating range of one parameter."""

    parameter: str
    unit: str
    low: float | None
    high: float | None


class AlarmSetpoint(ResponseModel):
    """A configured alarm on the asset."""

    alarm_name: str
    parameter: str
    setpoint: float | None = Field(description="None for alarms raised by a discrete state.")
    unit: str | None
    severity: Severity
    direction: str


class RelatedAsset(ResponseModel):
    """An asset connected to this one in the process."""

    asset_id: str
    asset_name: str
    relationship: str


class AssetMetadata(ResponseModel):
    """Engineering data of one asset."""

    asset_id: str
    asset_name: str
    tag: str
    asset_type: AssetType
    site: str
    unit: str
    area: str
    criticality: Criticality
    manufacturer: str
    model: str
    installed_on: date
    parent_system: str
    description: str
    design_limits: list[DesignLimit]
    alarm_setpoints: list[AlarmSetpoint]
    related_assets: list[RelatedAsset]
    maintenance_strategy: str


# --- alarms -----------------------------------------------------------------


class Alarm(ResponseModel):
    """One alarm occurrence."""

    alarm_id: str
    asset_id: str
    asset_name: str
    tag: str
    site: str
    unit: str
    alarm_name: str
    alarm_type: AlarmType
    severity: Severity
    priority: int
    status: AlarmStatus
    message: str
    parameter: str | None
    value: float | None
    setpoint: float | None
    unit_of_measure: str | None
    start_time: datetime
    acknowledged_time: datetime | None
    cleared_time: datetime | None
    ack_delay_seconds: float | None
    duration_seconds: float | None
    operator_id: str | None
    shelved: bool


class AlarmDetails(Alarm):
    """One alarm with its recent recurrence."""

    recurrence_count_30d: int
    previous_occurrence_id: str | None


class Pagination(ResponseModel):
    """Position within a paged result."""

    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_previous: bool


class AlarmPage(ResponseModel):
    """One page of alarms."""

    data: list[Alarm]
    pagination: Pagination


class TimeRangeEcho(ResponseModel):
    """The period an analysis was computed over."""

    start_time: datetime
    end_time: datetime


class SummaryGroup(ResponseModel):
    """KPIs for one combination of grouping values."""

    key: dict[str, str]
    kpis: dict[str, int | float | None]


class AlarmSummary(ResponseModel):
    """Totals and grouped KPIs for a set of alarms."""

    time_range: TimeRangeEcho
    group_by: list[str]
    kpis: list[str]
    totals: dict[str, int | float | None]
    groups: list[SummaryGroup]


class TrendPoint(ResponseModel):
    """Metric values for one time bucket."""

    bucket_start: datetime
    bucket_end: datetime
    values: dict[str, int | float | None]


class TrendAssessment(ResponseModel):
    """Direction of one metric over the period."""

    direction: TrendDirection
    change_percent: float | None


class AlarmTrends(ResponseModel):
    """Bucketed metrics and their overall direction."""

    time_range: TimeRangeEcho
    bucket: str
    metrics: list[str]
    series: list[TrendPoint]
    trend: dict[str, TrendAssessment]


class CorrelatedAlarm(ResponseModel):
    """One side of a correlated pair."""

    asset_id: str
    asset_name: str
    alarm_name: str


class CorrelationPair(ResponseModel):
    """Two alarms where the target tends to follow the source."""

    source: CorrelatedAlarm
    target: CorrelatedAlarm
    support: int = Field(description="Number of times the target followed the source.")
    confidence: float = Field(description="Share of source occurrences followed by the target.")
    lift: float
    avg_lag_seconds: float


class AlarmCorrelation(ResponseModel):
    """Correlated alarm pairs, strongest first."""

    time_range: TimeRangeEcho
    correlation_method: str
    lag_window_minutes: int
    severity_threshold: Severity
    alarms_considered: int
    pairs: list[CorrelationPair]


class FloodAlarmCount(ResponseModel):
    """How often one alarm occurred inside a flood window."""

    alarm_name: str
    asset_name: str
    count: int


class FloodAssetCount(ResponseModel):
    """How many alarms one asset raised inside a flood window."""

    asset_id: str
    asset_name: str
    count: int


class FloodWindow(ResponseModel):
    """A period during which the alarm rate exceeded the flood threshold."""

    start: datetime
    end: datetime
    alarm_count: int
    peak_count_in_window: int
    top_alarms: list[FloodAlarmCount]
    top_assets: list[FloodAssetCount]


class FloodAnalysis(ResponseModel):
    """Flood windows found for a unit or site."""

    unit: str | None
    site: str | None
    time_range: TimeRangeEcho
    threshold_count: int
    rolling_window_minutes: int
    flood_windows: list[FloodWindow]
    total_flood_windows: int
    total_alarms_in_floods: int
    percent_time_in_flood: float


class RationalizationCandidate(ResponseModel):
    """An alarm worth reviewing, with the reasons why."""

    asset_id: str
    asset_name: str
    alarm_name: str
    alarm_type: AlarmType
    severity: Severity
    occurrence_count: int
    chattering_count: int
    stale_count: int
    avg_ack_delay_seconds: float | None
    avg_duration_seconds: float | None
    reasons: list[RationalizationReason]
    suggested_action: str
    score: float


class RationalizationCandidates(ResponseModel):
    """Rationalization candidates, highest score first."""

    time_range: TimeRangeEcho
    recurrence_threshold: int
    stale_minutes_threshold: int
    candidates: list[RationalizationCandidate]
    total_candidates: int


class PriorityFactor(ResponseModel):
    """One input to the priority score."""

    name: str
    weight: float
    value: float
    contribution: float
    detail: str


class PriorityScore(ResponseModel):
    """Priority score of one alarm and how it was derived."""

    alarm_id: str
    asset_id: str
    asset_name: str
    alarm_name: str
    priority_score: float
    priority_band: PriorityBand
    factors: list[PriorityFactor]
    recommended_response_time_minutes: int


# --- recommendations --------------------------------------------------------


class RecommendedAction(ResponseModel):
    """One step the operator should take."""

    step: int
    action: str
    rationale: str
    category: RecommendationCategory


class ProbableCause(ResponseModel):
    """A likely cause of the alarm."""

    cause: str
    likelihood: Likelihood


class RelatedAlarm(ResponseModel):
    """An alarm raised around the same time."""

    alarm_id: str
    alarm_name: str
    asset_name: str
    severity: Severity
    start_time: datetime


class AssetContext(ResponseModel):
    """Where the asset sits and how important it is."""

    asset_type: AssetType
    criticality: Criticality
    site: str
    unit: str
    parent_system: str


class HistoricalPattern(ResponseModel):
    """How this alarm behaved on this asset before."""

    occurrences_last_90_days: int
    typical_time_to_clear_minutes: float | None
    most_common_co_alarm: str | None


class OperatorRecommendations(ResponseModel):
    """Recommended operator actions for one alarm."""

    alarm_id: str
    alarm_name: str
    asset_id: str
    asset_name: str
    severity: Severity
    recommendations: list[RecommendedAction]
    probable_causes: list[ProbableCause]
    related_alarms: list[RelatedAlarm] | None
    asset_context: AssetContext | None
    historical_pattern: HistoricalPattern | None


# --- calculations and KPIs --------------------------------------------------


class GeneratedCalculation(ResponseModel):
    """A registered KPI calculation, ready to execute."""

    calculation_id: str
    calculation_type: CalculationType
    language: str
    code: str = Field(description="The formula as illustrative text. It is never executed.")
    description: str
    output_unit: str
    filters: dict[str, Any]
    created_at: datetime


class BreakdownItem(ResponseModel):
    """One component of a calculation result."""

    key: str
    value: float | None


class CalculationOutcome(ResponseModel):
    """The value a calculation produced and how to read it."""

    value: float | None
    unit: str
    interpretation: str
    target: float | None
    meets_target: bool | None
    breakdown: list[BreakdownItem]


class CalculationResult(ResponseModel):
    """Result of executing a registered calculation."""

    calculation_id: str
    calculation_type: CalculationType
    status: str
    result: CalculationOutcome
    inputs_used: dict[str, Any]
    filters: dict[str, Any]


class KpiDefinition(ResponseModel):
    """Definition of one KPI."""

    name: str
    display_name: str
    description: str
    formula: str
    unit: str
    target: str | None
    source: str | None


class KpiDefinitions(ResponseModel):
    """The KPI catalogue."""

    kpis: list[KpiDefinition]
