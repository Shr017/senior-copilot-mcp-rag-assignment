"""Tests for the UTC time helpers."""

import time
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import BaseModel

from opskit.timeutil import UtcDatetime, elapsed_ms, parse_iso, to_iso, utc_now


def test_utc_now_is_timezone_aware_utc() -> None:
    assert utc_now().tzinfo is UTC


def test_to_iso_formats_utc_with_z_suffix() -> None:
    moment = datetime(2026, 7, 1, 8, 30, 5, tzinfo=UTC)

    assert to_iso(moment) == "2026-07-01T08:30:05Z"


def test_to_iso_converts_other_offsets_to_utc() -> None:
    india = timezone(timedelta(hours=5, minutes=30))
    moment = datetime(2026, 7, 1, 5, 30, 0, tzinfo=india)

    assert to_iso(moment) == "2026-07-01T00:00:00Z"


def test_to_iso_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="naive"):
        to_iso(datetime(2026, 7, 1, 0, 0, 0))  # noqa: DTZ001


def test_parse_iso_accepts_z_suffix() -> None:
    assert parse_iso("2026-05-01T00:00:00Z") == datetime(2026, 5, 1, tzinfo=UTC)


def test_parse_iso_treats_missing_offset_as_utc() -> None:
    assert parse_iso("2026-05-01T12:00:00") == datetime(2026, 5, 1, 12, tzinfo=UTC)


def test_parse_iso_normalises_offsets_to_utc() -> None:
    assert parse_iso("2026-05-01T05:30:00+05:30") == datetime(2026, 5, 1, tzinfo=UTC)


def test_parse_iso_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="Invalid isoformat"):
        parse_iso("not a timestamp")


def test_round_trip_preserves_the_instant() -> None:
    text = "2026-06-15T23:59:59Z"

    assert to_iso(parse_iso(text)) == text


class Period(BaseModel):
    start: UtcDatetime


@pytest.mark.parametrize(
    "text",
    ["2026-05-01T05:30:00+05:30", "2026-05-01T00:00:00Z", "2026-05-01T00:00:00", "2026-05-01"],
)
def test_utc_datetime_field_accepts_any_offset_or_none(text: str) -> None:
    period = Period.model_validate({"start": text})

    assert period.start == datetime(2026, 5, 1, tzinfo=UTC)
    assert to_iso(period.start) == "2026-05-01T00:00:00Z"


def test_utc_datetime_field_is_published_as_a_date_time() -> None:
    assert Period.model_json_schema()["properties"]["start"] == {
        "format": "date-time",
        "title": "Start",
        "type": "string",
    }


def test_elapsed_ms_is_the_time_since_a_reading_in_milliseconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(time, "perf_counter", lambda: 12.345678)

    assert elapsed_ms(12.0) == 345.68
