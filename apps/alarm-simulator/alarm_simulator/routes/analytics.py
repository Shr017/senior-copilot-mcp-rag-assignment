"""Analytics routes: summary, trends, correlation, floods, rationalization, priority."""

from datetime import timedelta
from typing import Final

from fastapi import APIRouter

from alarm_simulator.analytics.correlation import correlate_alarms
from alarm_simulator.analytics.flood import analyze_floods
from alarm_simulator.analytics.kpi_definitions import KPI_DEFINITIONS
from alarm_simulator.analytics.priority import score_alarm
from alarm_simulator.analytics.rationalization import find_rationalization_candidates
from alarm_simulator.analytics.recurrence import count_earlier_occurrences
from alarm_simulator.analytics.summary import summarize_alarms
from alarm_simulator.analytics.trends import TooManyBucketsError, compute_trends
from alarm_simulator.dependencies import MetaDep, RepositoryDep, alarm_or_404, asset_or_404
from alarm_simulator.errors import BadRequestError
from alarm_simulator.repository import AlarmFilter
from alarm_simulator.routes.support import analysis_time, build_response, frozen, scope_filter
from alarm_simulator.schemas.analytics import (
    CorrelationRequest,
    CorrelationResponse,
    FloodAnalysisRequest,
    FloodAnalysisResponse,
    PriorityScoreRequest,
    PriorityScoreResponse,
    RationalizationRequest,
    RationalizationResponse,
    SummaryRequest,
    SummaryResponse,
    TrendsRequest,
    TrendsResponse,
)
from alarm_simulator.schemas.calculations import KpiDefinitionsResponse

RECURRENCE_LOOK_BACK: Final = timedelta(days=30)

router = APIRouter(tags=["analytics"])


@router.post("/alarms/summary", summary="Grouped alarm counts and KPIs")
def alarm_summary(
    body: SummaryRequest, repository: RepositoryDep, meta: MetaDep
) -> SummaryResponse:
    """Compute the requested KPIs for the selection and for each group."""
    alarms = repository.find_alarms(
        scope_filter(
            body,
            body.time_range,
            severities=frozen(body.severity),
            alarm_types=frozen(body.alarm_types),
            statuses=frozen(body.status),
        )
    )
    summary = summarize_alarms(
        alarms,
        group_by=body.group_by,
        kpis=body.kpis,
        as_of=analysis_time(repository, body.time_range.end_time),
    )
    return build_response(
        SummaryResponse,
        summary,
        meta,
        time_range=body.time_range,
        group_by=body.group_by,
        kpis=body.kpis,
    )


@router.post("/alarms/trends", summary="Time-bucketed alarm metrics")
def alarm_trends(body: TrendsRequest, repository: RepositoryDep, meta: MetaDep) -> TrendsResponse:
    """Report each metric per time bucket and the direction it is moving in."""
    alarms = repository.find_alarms(
        scope_filter(body, body.time_range, severities=frozen(body.severity))
    )
    try:
        trends = compute_trends(
            alarms,
            start=body.time_range.start_time,
            end=body.time_range.end_time,
            bucket=body.bucket,
            metrics=body.metrics,
        )
    except TooManyBucketsError as error:
        raise BadRequestError(str(error)) from error
    return build_response(
        TrendsResponse,
        trends,
        meta,
        time_range=body.time_range,
        bucket=body.bucket,
        metrics=body.metrics,
    )


@router.post("/alarms/correlation", summary="Alarm pairs that occur together")
def alarm_correlation(
    body: CorrelationRequest, repository: RepositoryDep, meta: MetaDep
) -> CorrelationResponse:
    """Find alarms on the given assets that tend to follow one another."""
    alarms = repository.find_alarms(
        AlarmFilter(
            asset_ids=frozenset(body.asset_ids),
            minimum_severity=body.severity_threshold,
            start_time=body.time_range.start_time,
            end_time=body.time_range.end_time,
        )
    )
    result = correlate_alarms(
        alarms,
        start=body.time_range.start_time,
        end=body.time_range.end_time,
        lag_window=timedelta(minutes=body.lag_window_minutes),
        min_support=body.min_support,
    )
    return build_response(
        CorrelationResponse,
        result,
        meta,
        time_range=body.time_range,
        correlation_method=body.correlation_method,
        lag_window_minutes=body.lag_window_minutes,
        severity_threshold=body.severity_threshold,
    )


@router.post("/alarms/flood-analysis", summary="Alarm floods of a unit or site")
def flood_analysis(
    body: FloodAnalysisRequest, repository: RepositoryDep, meta: MetaDep
) -> FloodAnalysisResponse:
    """Find the periods in which alarms arrived faster than the threshold rate."""
    alarms = repository.find_alarms(
        AlarmFilter(
            site=body.site,
            unit=body.unit,
            start_time=body.time_range.start_time,
            end_time=body.time_range.end_time,
        )
    )
    analysis = analyze_floods(
        alarms,
        start=body.time_range.start_time,
        end=body.time_range.end_time,
        threshold_count=body.threshold_count,
        rolling_window=timedelta(minutes=body.rolling_window_minutes),
    )
    return build_response(
        FloodAnalysisResponse,
        analysis,
        meta,
        unit=body.unit,
        site=body.site,
        time_range=body.time_range,
        threshold_count=body.threshold_count,
        rolling_window_minutes=body.rolling_window_minutes,
    )


@router.post("/alarms/rationalization-candidates", summary="Recurring, stale and chattering alarms")
def rationalization_candidates(
    body: RationalizationRequest, repository: RepositoryDep, meta: MetaDep
) -> RationalizationResponse:
    """List the alarms that deserve a rationalization review, most pressing first."""
    alarms = repository.find_alarms(scope_filter(body, body.time_range))
    candidates = find_rationalization_candidates(
        alarms,
        as_of=analysis_time(repository, body.time_range.end_time),
        recurrence_threshold=body.recurrence_threshold,
        stale_threshold=timedelta(minutes=body.stale_minutes_threshold),
    )
    return build_response(
        RationalizationResponse,
        None,
        meta,
        time_range=body.time_range,
        recurrence_threshold=body.recurrence_threshold,
        stale_minutes_threshold=body.stale_minutes_threshold,
        candidates=candidates,
        total_candidates=len(candidates),
    )


@router.post("/alarms/priority-score", summary="Priority score of one alarm")
def priority_score(
    body: PriorityScoreRequest, repository: RepositoryDep, meta: MetaDep
) -> PriorityScoreResponse:
    """Score an alarm from its severity, its asset, its recurrence and its state."""
    alarm = alarm_or_404(repository, body.alarm_id)
    asset = asset_or_404(repository, alarm.asset_id)
    recurrence = count_earlier_occurrences(
        repository.occurrences_of(alarm), alarm, RECURRENCE_LOOK_BACK
    )
    return build_response(
        PriorityScoreResponse, score_alarm(alarm, asset.criticality, recurrence), meta
    )


@router.get("/analytics/kpi-definitions", summary="Definitions of the available KPIs")
def kpi_definitions(meta: MetaDep) -> KpiDefinitionsResponse:
    """Return what each KPI means, its formula, its unit and its target."""
    return build_response(KpiDefinitionsResponse, None, meta, kpis=KPI_DEFINITIONS)
