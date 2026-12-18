"""Helpers shared by the route modules."""

from collections.abc import Iterable
from dataclasses import fields, is_dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from alarm_simulator.repository import AlarmFilter, AlarmRepository
from alarm_simulator.schemas.common import Meta, Scope, TimeRange


def build_response[ResponseT: BaseModel](
    model: type[ResponseT], source: object | None, meta: Meta, /, **extra: Any
) -> ResponseT:
    """Build a response model from an analytics result plus request echoes.

    Args:
        model: The response model to build.
        source: A dataclass whose fields become response fields, or ``None``.
        meta: The request metadata to attach.
        **extra: Further response fields, typically echoes of the request.
    """
    values: dict[str, Any] = {}
    if source is not None:
        if not is_dataclass(source):
            raise TypeError(f"expected a dataclass instance, got {type(source).__name__}")
        values.update({field.name: getattr(source, field.name) for field in fields(source)})
    values.update(extra)
    values["meta"] = meta
    return model.model_validate(values)


def frozen[ItemT](items: Iterable[ItemT] | None) -> frozenset[ItemT] | None:
    """Return the items as a frozen set, keeping ``None`` for "no restriction"."""
    return None if items is None else frozenset(items)


def scope_filter(scope: Scope, time_range: TimeRange, **criteria: Any) -> AlarmFilter:
    """Build the alarm filter for a request scope and time range."""
    return AlarmFilter(
        asset_ids=frozen(scope.asset_ids),
        site=scope.site,
        unit=scope.unit,
        start_time=time_range.start_time,
        end_time=time_range.end_time,
        **criteria,
    )


def analysis_time(repository: AlarmRepository, range_end: datetime) -> datetime:
    """Return the instant an analysis of a time range is made at.

    An alarm that has not cleared is measured up to the end of the analysed
    range, but never beyond the reference time: the simulated plant has no
    future.
    """
    return min(range_end, repository.dataset.reference_time)
