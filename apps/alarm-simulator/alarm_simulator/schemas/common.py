"""Schema pieces shared by requests and responses: time, metadata and errors."""

from datetime import UTC, datetime
from typing import Annotated, Any, Final, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
    model_validator,
)

from opskit.timeutil import parse_iso, to_iso

MAX_SCOPE_ASSETS: Final = 100
MAX_NAME_LENGTH: Final = 64


def _to_utc(value: object) -> datetime:
    """Accept ISO 8601 text or a datetime; a value without an offset is UTC."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if isinstance(value, str):
        return parse_iso(value)
    raise ValueError("expected an ISO 8601 timestamp")


UtcDateTime = Annotated[
    datetime,
    BeforeValidator(_to_utc),
    PlainSerializer(to_iso, return_type=str),
    WithJsonSchema({"type": "string", "format": "date-time", "examples": ["2026-07-01T00:00:00Z"]}),
]
"""A UTC instant: parsed from ISO 8601 text and written with a ``Z`` suffix."""


Identifier = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH)
]
"""An asset, alarm or calculation identifier, or the name of a site or unit."""


class RequestModel(BaseModel):
    """Base of every request body: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


class ResponseModel(BaseModel):
    """Base of every response model: can be built from domain objects."""

    model_config = ConfigDict(from_attributes=True)


class TimeRange(RequestModel):
    """A half-open time interval ``[start_time, end_time)``."""

    start_time: UtcDateTime
    end_time: UtcDateTime

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be before end_time")
        return self


class Scope(RequestModel):
    """Which part of the plant a request covers; every field narrows it."""

    asset_ids: list[Identifier] | None = Field(
        default=None, min_length=1, max_length=MAX_SCOPE_ASSETS
    )
    site: Identifier | None = None
    unit: Identifier | None = None


class TimeRangeEcho(ResponseModel):
    """The time range a response was computed for."""

    start_time: UtcDateTime
    end_time: UtcDateTime


class Meta(ResponseModel):
    """Request metadata echoed in every response body."""

    trace_id: str
    client_id: str | None
    metadata_tag: str | None
    request_id: str
    generated_at: UtcDateTime


class ErrorDetail(ResponseModel):
    """What went wrong, in a form a client can branch on."""

    code: str
    message: str
    details: list[dict[str, Any]] | None


class ErrorResponse(ResponseModel):
    """The body of every error response."""

    error: ErrorDetail
    meta: Meta
