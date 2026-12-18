"""The operator recommendation route."""

from fastapi import APIRouter

from alarm_simulator.analytics.recommendations import (
    describe_history,
    find_related_alarms,
    recommend_actions,
)
from alarm_simulator.dependencies import MetaDep, RepositoryDep, alarm_or_404, asset_or_404
from alarm_simulator.domain import Alarm, Asset
from alarm_simulator.repository import AlarmRepository
from alarm_simulator.routes.support import build_response
from alarm_simulator.schemas.recommendations import OperatorActionsRequest, OperatorActionsResponse

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


def _related_alarms(repository: AlarmRepository, alarm: Alarm, asset: Asset) -> tuple[Alarm, ...]:
    """Return alarms near ``alarm`` in time on its asset and the related assets."""
    candidates = list(repository.alarms_of_asset(asset.asset_id))
    for related in asset.related_assets:
        candidates += repository.alarms_of_asset(related.asset_id)
    return find_related_alarms(alarm, candidates)


@router.post("/operator-actions", summary="Recommended operator actions for one alarm")
def operator_actions(
    body: OperatorActionsRequest, repository: RepositoryDep, meta: MetaDep
) -> OperatorActionsResponse:
    """Recommend a response to an alarm, with optional context and history."""
    alarm = alarm_or_404(repository, body.alarm_id)
    asset = asset_or_404(repository, alarm.asset_id)
    asset_alarms = repository.alarms_of_asset(asset.asset_id)
    guidance = recommend_actions(alarm, asset, asset_alarms)
    history = (
        describe_history(alarm, asset_alarms, repository.dataset.reference_time)
        if body.include_historical_pattern
        else None
    )
    return build_response(
        OperatorActionsResponse,
        guidance,
        meta,
        alarm_id=alarm.alarm_id,
        alarm_name=alarm.alarm_name,
        asset_id=alarm.asset_id,
        asset_name=alarm.asset_name,
        severity=alarm.severity,
        related_alarms=_related_alarms(repository, alarm, asset) if body.include_related else None,
        asset_context=asset if body.include_asset_context else None,
        historical_pattern=history,
    )
