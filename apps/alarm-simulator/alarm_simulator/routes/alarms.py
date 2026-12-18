"""Alarm routes: the filtered list and the single alarm."""

from datetime import timedelta
from enum import StrEnum
from typing import Annotated, Final

from fastapi import APIRouter, Query

from alarm_simulator.analytics.recurrence import count_earlier_occurrences, previous_occurrence
from alarm_simulator.dependencies import MetaDep, RepositoryDep, alarm_or_404
from alarm_simulator.domain import AlarmStatus, AlarmType, Severity
from alarm_simulator.errors import InvalidParameterError
from alarm_simulator.repository import AlarmFilter, SortField, SortOrder
from alarm_simulator.routes.support import build_response, frozen
from alarm_simulator.schemas.alarms import (
    AlarmDetailResponse,
    AlarmListResponse,
    AlarmModel,
    Pagination,
)
from alarm_simulator.schemas.common import Identifier, UtcDateTime

DEFAULT_PAGE_SIZE: Final = 50
MAX_PAGE_SIZE: Final = 500
RECURRENCE_LOOK_BACK: Final = timedelta(days=30)

router = APIRouter(prefix="/alarms", tags=["alarms"])


def _parse_list[EnumT: StrEnum](
    parameter: str, raw: str | None, vocabulary: type[EnumT]
) -> frozenset[EnumT] | None:
    """Parse a comma-separated query value into members of ``vocabulary``.

    Raises:
        InvalidParameterError: If any item is not a member.
    """
    if raw is None:
        return None
    members: list[EnumT] = []
    for item in (part.strip().lower() for part in raw.split(",")):
        try:
            members.append(vocabulary(item))
        except ValueError:
            allowed = ", ".join(member.value for member in vocabulary)
            raise InvalidParameterError(
                f"Invalid value for query parameter {parameter!r}.",
                details=[
                    {
                        "field": f"query.{parameter}",
                        "message": f"{item!r} is not one of: {allowed}",
                        "type": "enum",
                    }
                ],
            ) from None
    return frozen(members)


@router.get("", summary="List alarms with filters, sorting and pagination")
def list_alarms(
    repository: RepositoryDep,
    meta: MetaDep,
    asset_id: Annotated[Identifier | None, Query(description="Alarms of one asset.")] = None,
    site: Annotated[Identifier | None, Query(description="Alarms of one site.")] = None,
    unit: Annotated[Identifier | None, Query(description="Alarms of one unit.")] = None,
    severity: Annotated[
        str | None, Query(description="Comma-separated: low, medium, high, critical.")
    ] = None,
    status: Annotated[
        str | None,
        Query(description="Comma-separated: active, acknowledged, cleared, shelved."),
    ] = None,
    alarm_type: Annotated[
        str | None, Query(description="Comma-separated: process, safety, device, system.")
    ] = None,
    start_time: Annotated[
        UtcDateTime | None, Query(description="Alarms that started at or after this time.")
    ] = None,
    end_time: Annotated[
        UtcDateTime | None, Query(description="Alarms that started before this time.")
    ] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    sort_by: SortField = SortField.START_TIME,
    sort_order: SortOrder = SortOrder.DESC,
) -> AlarmListResponse:
    """Return one page of the alarms that meet every given filter."""
    if start_time is not None and end_time is not None and start_time >= end_time:
        raise InvalidParameterError(
            "Invalid time range.",
            details=[
                {
                    "field": "query.start_time",
                    "message": "start_time must be before end_time",
                    "type": "value_error",
                }
            ],
        )
    criteria = AlarmFilter(
        asset_ids=None if asset_id is None else frozenset({asset_id}),
        site=site,
        unit=unit,
        severities=_parse_list("severity", severity, Severity),
        statuses=_parse_list("status", status, AlarmStatus),
        alarm_types=_parse_list("alarm_type", alarm_type, AlarmType),
        start_time=start_time,
        end_time=end_time,
    )
    found = repository.list_alarms(
        criteria, sort_by=sort_by, sort_order=sort_order, page=page, page_size=page_size
    )
    return AlarmListResponse(
        data=[AlarmModel.model_validate(alarm) for alarm in found.items],
        pagination=Pagination.model_validate(found),
        meta=meta,
    )


@router.get("/{alarm_id}", summary="One alarm with its recurrence history")
def get_alarm(alarm_id: str, repository: RepositoryDep, meta: MetaDep) -> AlarmDetailResponse:
    """Return an alarm, how often it recurred in the 30 days before, and its predecessor."""
    alarm = alarm_or_404(repository, alarm_id)
    occurrences = repository.occurrences_of(alarm)
    previous = previous_occurrence(occurrences, alarm)
    return build_response(
        AlarmDetailResponse,
        alarm,
        meta,
        ack_delay_seconds=alarm.ack_delay_seconds,
        duration_seconds=alarm.duration_seconds,
        recurrence_count_30d=count_earlier_occurrences(occurrences, alarm, RECURRENCE_LOOK_BACK),
        previous_occurrence_id=None if previous is None else previous.alarm_id,
    )
