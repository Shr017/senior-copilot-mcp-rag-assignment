"""Schemas of the operator recommendation endpoint."""

from alarm_simulator.analytics.playbooks.model import Likelihood, StepCategory
from alarm_simulator.domain import Criticality, Severity
from alarm_simulator.schemas.common import (
    Identifier,
    Meta,
    RequestModel,
    ResponseModel,
    UtcDateTime,
)


class OperatorActionsRequest(RequestModel):
    """Body of ``POST /recommendations/operator-actions``."""

    alarm_id: Identifier
    include_related: bool = False
    include_asset_context: bool = False
    include_historical_pattern: bool = False


class RecommendationModel(ResponseModel):
    """One numbered step of the recommended response."""

    step: int
    action: str
    rationale: str
    category: StepCategory


class ProbableCauseModel(ResponseModel):
    """A probable cause and how likely it is relative to the others."""

    cause: str
    likelihood: Likelihood


class RelatedAlarmModel(ResponseModel):
    """An alarm that started close in time on the asset or a related asset."""

    alarm_id: str
    alarm_name: str
    asset_name: str
    severity: Severity
    start_time: UtcDateTime


class AssetContextModel(ResponseModel):
    """Where the alarming asset sits in the plant."""

    asset_type: str
    criticality: Criticality
    site: str
    unit: str
    parent_system: str


class HistoricalPatternModel(ResponseModel):
    """How the same alarm has behaved on the asset over the last 90 days."""

    occurrences_last_90_days: int
    typical_time_to_clear_minutes: float | None
    most_common_co_alarm: str | None


class OperatorActionsResponse(ResponseModel):
    """Body of ``POST /recommendations/operator-actions``.

    The three optional sections are null unless the request asked for them.
    """

    alarm_id: str
    alarm_name: str
    asset_id: str
    asset_name: str
    severity: Severity
    recommendations: list[RecommendationModel]
    probable_causes: list[ProbableCauseModel]
    related_alarms: list[RelatedAlarmModel] | None
    asset_context: AssetContextModel | None
    historical_pattern: HistoricalPatternModel | None
    meta: Meta
