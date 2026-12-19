"""UTC time helpers.

Every timestamp in the system is timezone-aware UTC and crosses process
boundaries as ISO 8601 text with a ``Z`` suffix. These helpers are the only
place where that convention is written down.
"""

import time
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator

_ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


_MILLISECONDS_PER_SECOND = 1000.0


def utc_now() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


def to_iso(moment: datetime) -> str:
    """Format a timezone-aware datetime as ISO 8601 UTC with second precision.

    Raises:
        ValueError: If ``moment`` carries no timezone. A naive datetime has no
            defined instant, so formatting it would silently invent one.
    """
    if moment.tzinfo is None:
        raise ValueError("cannot format a naive datetime; attach a timezone first")
    return moment.astimezone(UTC).strftime(_ISO_FORMAT)


def as_utc(moment: datetime) -> datetime:
    """Return ``moment`` in UTC; a datetime without a timezone is taken to be UTC.

    This is the rule of the Alarm API contract for timestamps that carry no
    offset, applied wherever a timestamp enters the system from outside.
    """
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


# A datetime field of a tool input. Whatever offset the caller wrote, or none,
# the handler receives a timezone-aware UTC value.
UtcDatetime = Annotated[datetime, AfterValidator(as_utc)]


def parse_iso(text: str) -> datetime:
    """Parse ISO 8601 text into a timezone-aware UTC datetime.

    Text without an offset is interpreted as UTC, which is what the Alarm API
    contract specifies for its query parameters.

    Raises:
        ValueError: If ``text`` is not a valid ISO 8601 timestamp.
    """
    return as_utc(datetime.fromisoformat(text.strip()))


def elapsed_ms(started: float) -> float:
    """Return the milliseconds since ``started``, a ``time.perf_counter`` reading."""
    return round((time.perf_counter() - started) * _MILLISECONDS_PER_SECOND, 2)
