"""Request models for the Alarm Management API.

One model per operation. The same models serve as the input contracts of the
MCP tools, so their field descriptions are written for a reader who has to
decide which arguments to supply.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from connectors.alarm_api.vocabulary import (
    AlarmSortField,
    AlarmStatus,
    AlarmType,
    AssetType,
    CalculationType,
    CorrelationMethod,
    Severity,
    SortOrder,
    SummaryDimension,
    SummaryKpi,
    TrendBucket,
    TrendMetric,
)
from opskit.timeutil import UtcDatetime

MAX_PAGE_SIZE = 500
MAX_SEARCH_LIMIT = 100
MAX_CORRELATION_ASSETS = 20


def _default_summary_kpis() -> list[SummaryKpi]:
    return ["alarm_count"]


def _default_trend_metrics() -> list[TrendMetric]:
    return ["alarm_count"]


class RequestModel(BaseModel):
    """Base for request models: unknown fields are an error, not ignored."""

    model_config = ConfigDict(extra="forbid")


class TimeRange(RequestModel):
    """A half-open period ``[start_time, end_time)`` in UTC."""

    start_time: UtcDatetime = Field(description="Start of the period, ISO 8601 UTC, inclusive.")
    end_time: UtcDatetime = Field(description="End of the period, ISO 8601 UTC, exclusive.")

    @model_validator(mode="after")
    def _start_before_end(self) -> Self:
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be earlier than end_time")
        return self


class ScopedRequest(RequestModel):
    """Fields that narrow an analysis to assets, a site or a unit."""

    asset_ids: list[str] | None = Field(
        default=None,
        description="Limit to these asset identifiers, for example ['AST-1001'].",
    )
    site: str | None = Field(default=None, description="Limit to one site, e.g. 'NorthPlant'.")
    unit: str | None = Field(default=None, description="Limit to one unit, e.g. 'Unit 2'.")


class AssetSearchRequest(RequestModel):
    """Find assets by name, tag or type."""

    query: str = Field(
        min_length=1,
        max_length=200,
        description="Free text matched against asset name, tag and type.",
    )
    site: str | None = Field(default=None, description="Only assets at this site.")
    unit: str | None = Field(default=None, description="Only assets in this unit.")
    asset_type: AssetType | None = Field(default=None, description="Only assets of this type.")
    limit: int = Field(
        default=10, ge=1, le=MAX_SEARCH_LIMIT, description="Maximum number of results."
    )


class AlarmListRequest(RequestModel):
    """Filter, sort and page through alarm records."""

    asset_id: str | None = Field(default=None, description="Only alarms of this asset.")
    site: str | None = Field(default=None, description="Only alarms at this site.")
    unit: str | None = Field(default=None, description="Only alarms in this unit.")
    severity: list[Severity] | None = Field(default=None, description="Only these severities.")
    status: list[AlarmStatus] | None = Field(default=None, description="Only these statuses.")
    alarm_type: list[AlarmType] | None = Field(default=None, description="Only these types.")
    start_time: UtcDatetime | None = Field(
        default=None, description="Only alarms that started at or after this time."
    )
    end_time: UtcDatetime | None = Field(
        default=None, description="Only alarms that started before this time."
    )
    page: int = Field(default=1, ge=1, description="Page number, starting at 1.")
    page_size: int = Field(default=50, ge=1, le=MAX_PAGE_SIZE, description="Alarms per page.")
    sort_by: AlarmSortField = Field(default="start_time", description="Field to sort by.")
    sort_order: SortOrder = Field(default="desc", description="Sort direction.")


class AlarmSummaryRequest(ScopedRequest):
    """Aggregate alarms into groups and compute KPIs per group."""

    time_range: TimeRange
    severity: list[Severity] | None = Field(default=None, description="Only these severities.")
    alarm_types: list[AlarmType] | None = Field(default=None, description="Only these types.")
    status: list[AlarmStatus] | None = Field(default=None, description="Only these statuses.")
    group_by: list[SummaryDimension] = Field(
        default_factory=list,
        description="Dimensions to group by. Empty returns totals only.",
    )
    kpis: list[SummaryKpi] = Field(
        default_factory=_default_summary_kpis,
        min_length=1,
        description="KPIs to compute for the totals and for each group.",
    )


class AlarmTrendsRequest(ScopedRequest):
    """Compute metrics per time bucket."""

    time_range: TimeRange
    severity: list[Severity] | None = Field(default=None, description="Only these severities.")
    bucket: TrendBucket = Field(default="daily", description="Width of each time bucket.")
    metrics: list[TrendMetric] = Field(
        default_factory=_default_trend_metrics,
        min_length=1,
        description="Metrics to compute per bucket.",
    )


class AlarmCorrelationRequest(RequestModel):
    """Find alarms that tend to follow one another on the given assets."""

    asset_ids: list[str] = Field(
        min_length=1,
        max_length=MAX_CORRELATION_ASSETS,
        description="Assets whose alarms are compared with one another.",
    )
    time_range: TimeRange
    correlation_method: CorrelationMethod = Field(
        default="cooccurrence", description="Correlation method."
    )
    lag_window_minutes: int = Field(
        default=15,
        ge=1,
        le=240,
        description="A second alarm counts as related when it starts within this many minutes.",
    )
    severity_threshold: Severity = Field(
        default="low", description="Ignore alarms below this severity."
    )
    min_support: int = Field(
        default=1, ge=1, description="Minimum number of co-occurrences for a pair to be reported."
    )


class FloodAnalysisRequest(RequestModel):
    """Detect alarm floods in a unit or at a site."""

    unit: str | None = Field(default=None, description="Unit to analyse, e.g. 'Unit 2'.")
    site: str | None = Field(default=None, description="Site to analyse, e.g. 'NorthPlant'.")
    time_range: TimeRange
    threshold_count: int = Field(
        default=10, ge=1, description="Alarms within the rolling window that constitute a flood."
    )
    rolling_window_minutes: int = Field(
        default=10, ge=1, le=1440, description="Width of the rolling window."
    )

    @model_validator(mode="after")
    def _needs_unit_or_site(self) -> Self:
        if self.unit is None and self.site is None:
            raise ValueError("either unit or site is required")
        return self


class RationalizationRequest(ScopedRequest):
    """List alarms that are candidates for rationalization."""

    time_range: TimeRange
    recurrence_threshold: int = Field(
        default=5, ge=1, description="Occurrences at or above which an alarm counts as recurring."
    )
    stale_minutes_threshold: int = Field(
        default=180, ge=1, description="Minutes active after which an alarm counts as stale."
    )


class AlarmReference(RequestModel):
    """Identify one alarm."""

    alarm_id: str = Field(min_length=1, description="Alarm identifier, e.g. 'ALM-000123'.")


class AssetReference(RequestModel):
    """Identify one asset."""

    asset_id: str = Field(min_length=1, description="Asset identifier, e.g. 'AST-1001'.")


class OperatorRecommendationsRequest(AlarmReference):
    """Ask for recommended operator actions for one alarm."""

    include_related: bool = Field(
        default=False, description="Include alarms raised around the same time."
    )
    include_asset_context: bool = Field(
        default=False, description="Include type, criticality and location of the asset."
    )
    include_historical_pattern: bool = Field(
        default=False, description="Include how often and how long this alarm occurred before."
    )


class CalculationFilters(RequestModel):
    """The data a KPI calculation runs over."""

    site: str | None = Field(default=None, description="Limit to one site.")
    unit: str | None = Field(default=None, description="Limit to one unit.")
    asset_ids: list[str] | None = Field(default=None, description="Limit to these assets.")
    start_time: UtcDatetime = Field(description="Start of the period, ISO 8601 UTC, inclusive.")
    end_time: UtcDatetime = Field(description="End of the period, ISO 8601 UTC, exclusive.")

    @model_validator(mode="after")
    def _start_before_end(self) -> Self:
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be earlier than end_time")
        return self


class GenerateCalculationRequest(RequestModel):
    """Register a KPI calculation."""

    calculation_type: CalculationType = Field(description="Which KPI to calculate.")
    filters: CalculationFilters


class ExecuteCalculationRequest(RequestModel):
    """Run a registered KPI calculation."""

    calculation_id: str = Field(
        min_length=1, description="Identifier returned when the calculation was generated."
    )
    filters: CalculationFilters | None = Field(
        default=None,
        description="Replace the filters the calculation was generated with. Optional.",
    )
