"""Schemas of the alarm list and alarm detail endpoints."""

from alarm_simulator.domain import AlarmStatus, AlarmType, Severity
from alarm_simulator.schemas.common import Meta, ResponseModel, UtcDateTime


class AlarmModel(ResponseModel):
    """One alarm occurrence.

    ``acknowledged_time``, ``cleared_time`` and the two derived durations are
    null until the alarm is acknowledged or cleared. ``value``, ``setpoint``
    and ``unit_of_measure`` are null for discrete alarms.
    """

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
    parameter: str
    value: float | None
    setpoint: float | None
    unit_of_measure: str | None
    start_time: UtcDateTime
    acknowledged_time: UtcDateTime | None
    cleared_time: UtcDateTime | None
    ack_delay_seconds: int | None
    duration_seconds: int | None
    operator_id: str | None
    shelved: bool


class Pagination(ResponseModel):
    """Where a page sits in the full result."""

    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_previous: bool


class AlarmListResponse(ResponseModel):
    """Body of ``GET /alarms``."""

    data: list[AlarmModel]
    pagination: Pagination
    meta: Meta


class AlarmDetailResponse(AlarmModel):
    """Body of ``GET /alarms/{alarm_id}``: the alarm with its recurrence history."""

    recurrence_count_30d: int
    previous_occurrence_id: str | None
    meta: Meta
