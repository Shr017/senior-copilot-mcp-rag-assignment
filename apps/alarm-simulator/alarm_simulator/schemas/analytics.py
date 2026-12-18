"""Schemas of the analytics endpoints.

Covers summary, trends, correlation, flood analysis, rationalization
candidates and priority score.
"""

from typing import Final, Literal, Self

from pydantic import Field, model_validator

from alarm_simulator.analytics.rationalization import Reason
from alarm_simulator.analytics.summary import GroupDimension, SummaryKpi
from alarm_simulator.analytics.trends import Bucket, TrendDirection, TrendMetric
from alarm_simulator.domain import AlarmStatus, AlarmType, Severity
from alarm_simulator.schemas.common import (
    Identifier,
    Meta,
    RequestModel,
    ResponseModel,
    Scope,
    TimeRange,
    TimeRangeEcho,
    UtcDateTime,
)

MAX_CORRELATION_ASSETS: Final = 20
MAX_LAG_WINDOW_MINUTES: Final = 240
MAX_ROLLING_WINDOW_MINUTES: Final = 1440

# Requests -----------------------------------------------------------------


class SummaryRequest(Scope):
    """Body of ``POST /alarms/summary``."""

    time_range: TimeRange
    severity: list[Severity] | None = None
    alarm_types: list[AlarmType] | None = None
    status: list[AlarmStatus] | None = None
    group_by: list[GroupDimension] = Field(default_factory=list)
    kpis: list[SummaryKpi] = Field(default_factory=lambda: [SummaryKpi.ALARM_COUNT], min_length=1)


class TrendsRequest(Scope):
    """Body of ``POST /alarms/trends``."""

    time_range: TimeRange
    severity: list[Severity] | None = None
    bucket: Bucket = Bucket.DAILY
    metrics: list[TrendMetric] = Field(
        default_factory=lambda: [TrendMetric.ALARM_COUNT], min_length=1
    )


class CorrelationRequest(RequestModel):
    """Body of ``POST /alarms/correlation``."""

    asset_ids: list[Identifier] = Field(min_length=1, max_length=MAX_CORRELATION_ASSETS)
    time_range: TimeRange
    correlation_method: Literal["cooccurrence"] = "cooccurrence"
    lag_window_minutes: int = Field(default=15, ge=1, le=MAX_LAG_WINDOW_MINUTES)
    severity_threshold: Severity = Severity.LOW
    min_support: int = Field(default=1, ge=1)


class FloodAnalysisRequest(RequestModel):
    """Body of ``POST /alarms/flood-analysis``; needs a unit, a site or both."""

    unit: Identifier | None = None
    site: Identifier | None = None
    time_range: TimeRange
    threshold_count: int = Field(default=10, ge=2)
    rolling_window_minutes: int = Field(default=10, ge=1, le=MAX_ROLLING_WINDOW_MINUTES)

    @model_validator(mode="after")
    def _require_area(self) -> Self:
        if self.unit is None and self.site is None:
            raise ValueError("unit or site is required")
        return self


class RationalizationRequest(Scope):
    """Body of ``POST /alarms/rationalization-candidates``."""

    time_range: TimeRange
    recurrence_threshold: int = Field(default=5, ge=1)
    stale_minutes_threshold: int = Field(default=180, ge=1)


class PriorityScoreRequest(RequestModel):
    """Body of ``POST /alarms/priority-score``."""

    alarm_id: Identifier


# Responses ----------------------------------------------------------------

type KpiValue = int | float | None


class SummaryGroupModel(ResponseModel):
    """KPIs of the alarms sharing one combination of dimension values."""

    key: dict[str, str]
    kpis: dict[str, KpiValue]


class SummaryResponse(ResponseModel):
    """Body of ``POST /alarms/summary``."""

    time_range: TimeRangeEcho
    group_by: list[GroupDimension]
    kpis: list[SummaryKpi]
    totals: dict[str, KpiValue]
    groups: list[SummaryGroupModel]
    meta: Meta


class TrendPointModel(ResponseModel):
    """Metric values for one bucket ``[bucket_start, bucket_end)``."""

    bucket_start: UtcDateTime
    bucket_end: UtcDateTime
    values: dict[str, float | None]


class MetricTrendModel(ResponseModel):
    """Direction of a metric; ``change_percent`` is null when undefined."""

    direction: TrendDirection
    change_percent: float | None


class TrendsResponse(ResponseModel):
    """Body of ``POST /alarms/trends``."""

    time_range: TimeRangeEcho
    bucket: Bucket
    metrics: list[TrendMetric]
    series: list[TrendPointModel]
    trend: dict[str, MetricTrendModel]
    meta: Meta


class AlarmSignatureModel(ResponseModel):
    """A configured alarm on a specific asset."""

    asset_id: str
    asset_name: str
    alarm_name: str


class CorrelatedPairModel(ResponseModel):
    """How strongly ``source`` is followed by ``target`` within the lag window."""

    source: AlarmSignatureModel
    target: AlarmSignatureModel
    support: int
    confidence: float
    lift: float
    avg_lag_seconds: float


class CorrelationResponse(ResponseModel):
    """Body of ``POST /alarms/correlation``."""

    time_range: TimeRangeEcho
    correlation_method: Literal["cooccurrence"]
    lag_window_minutes: int
    severity_threshold: Severity
    alarms_considered: int
    pairs: list[CorrelatedPairModel]
    meta: Meta


class AlarmContributionModel(ResponseModel):
    """How often one alarm rang during a flood."""

    alarm_name: str
    asset_name: str
    count: int


class AssetContributionModel(ResponseModel):
    """How many alarms one asset raised during a flood."""

    asset_id: str
    asset_name: str
    count: int


class FloodWindowModel(ResponseModel):
    """One flood: the alarms that started in ``[start, end)``."""

    start: UtcDateTime
    end: UtcDateTime
    alarm_count: int
    peak_count_in_window: int
    top_alarms: list[AlarmContributionModel]
    top_assets: list[AssetContributionModel]


class FloodAnalysisResponse(ResponseModel):
    """Body of ``POST /alarms/flood-analysis``; the largest flood comes first."""

    unit: str | None
    site: str | None
    time_range: TimeRangeEcho
    threshold_count: int
    rolling_window_minutes: int
    flood_windows: list[FloodWindowModel]
    total_flood_windows: int
    total_alarms_in_floods: int
    percent_time_in_flood: float
    meta: Meta


class RationalizationCandidateModel(ResponseModel):
    """A configured alarm put forward for rationalization."""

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
    reasons: list[Reason]
    suggested_action: str
    score: float


class RationalizationResponse(ResponseModel):
    """Body of ``POST /alarms/rationalization-candidates``."""

    time_range: TimeRangeEcho
    recurrence_threshold: int
    stale_minutes_threshold: int
    candidates: list[RationalizationCandidateModel]
    total_candidates: int
    meta: Meta


class PriorityFactorModel(ResponseModel):
    """One input to a priority score."""

    name: str
    weight: float
    value: float
    contribution: float
    detail: str


class PriorityScoreResponse(ResponseModel):
    """Body of ``POST /alarms/priority-score``."""

    alarm_id: str
    asset_id: str
    asset_name: str
    alarm_name: str
    priority_score: float
    priority_band: Literal["P1", "P2", "P3", "P4"]
    factors: list[PriorityFactorModel]
    recommended_response_time_minutes: int
    meta: Meta
