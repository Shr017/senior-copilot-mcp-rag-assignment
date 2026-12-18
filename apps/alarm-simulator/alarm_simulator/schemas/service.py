"""Schemas of the service endpoints: health and fault injection."""

from typing import Final, Literal

from pydantic import Field

from alarm_simulator.faults import FaultMode
from alarm_simulator.schemas.common import (
    Meta,
    RequestModel,
    ResponseModel,
    TimeRangeEcho,
    UtcDateTime,
)

MAX_FAULT_DELAY_MS: Final = 60_000


class DatasetCounts(ResponseModel):
    """Size of the dataset being served."""

    assets: int
    alarms: int


class HealthResponse(ResponseModel):
    """Body of ``GET /health``."""

    status: Literal["ok"]
    service: str
    version: str
    reference_time: UtcDateTime
    data_window: TimeRangeEcho
    counts: DatasetCounts
    meta: Meta


class FaultRequest(RequestModel):
    """Body of ``POST /admin/faults``."""

    path_prefix: str = Field(min_length=1, max_length=200, pattern=r"^/")
    mode: FaultMode
    status_code: int = Field(default=503, ge=400, le=599)
    delay_ms: int = Field(default=0, ge=0, le=MAX_FAULT_DELAY_MS)
    remaining: int | None = Field(default=None, ge=1)


class FaultModel(ResponseModel):
    """A registered fault; ``remaining`` is null when it never expires."""

    fault_id: str
    path_prefix: str
    mode: FaultMode
    status_code: int
    delay_ms: int
    remaining: int | None


class FaultResponse(FaultModel):
    """Body of ``POST /admin/faults``."""

    meta: Meta


class FaultListResponse(ResponseModel):
    """Body of ``GET /admin/faults``."""

    faults: list[FaultModel]
    meta: Meta


class FaultsClearedResponse(ResponseModel):
    """Body of ``DELETE /admin/faults``."""

    removed: int
    meta: Meta
