"""In-memory query layer over the dataset: look up, filter, sort and paginate.

The repository is read-only. It builds its indexes once from an immutable
dataset, so it can be shared by concurrent requests without locking.
"""

import math
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from alarm_simulator.asset_search import AssetSearchResult, search_assets
from alarm_simulator.dataset import Dataset
from alarm_simulator.domain import Alarm, AlarmStatus, AlarmType, Asset, Severity


class AssetNotFoundError(LookupError):
    """No asset has the requested identifier."""


class AlarmNotFoundError(LookupError):
    """No alarm has the requested identifier."""


class SortField(StrEnum):
    """Alarm attributes that a list can be sorted by."""

    START_TIME = "start_time"
    SEVERITY = "severity"
    PRIORITY = "priority"
    ACK_DELAY_SECONDS = "ack_delay_seconds"
    DURATION_SECONDS = "duration_seconds"


class SortOrder(StrEnum):
    """Direction of a sort."""

    ASC = "asc"
    DESC = "desc"


@dataclass(frozen=True, slots=True)
class AlarmFilter:
    """Criteria for selecting alarms; a criterion left as ``None`` is not applied.

    The time range is half-open: an alarm is selected when its start time is
    at or after ``start_time`` and before ``end_time``. Site and unit names
    are compared without regard to case.
    """

    asset_ids: frozenset[str] | None = None
    site: str | None = None
    unit: str | None = None
    severities: frozenset[Severity] | None = None
    minimum_severity: Severity | None = None
    statuses: frozenset[AlarmStatus] | None = None
    alarm_types: frozenset[AlarmType] | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None

    def matches(self, alarm: Alarm) -> bool:
        """Return True when ``alarm`` meets every criterion except the time range."""
        return (
            (self.asset_ids is None or alarm.asset_id in self.asset_ids)
            and (self.site is None or alarm.site.casefold() == self.site.casefold())
            and (self.unit is None or alarm.unit.casefold() == self.unit.casefold())
            and (self.severities is None or alarm.severity in self.severities)
            and (self.minimum_severity is None or alarm.severity.rank >= self.minimum_severity.rank)
            and (self.statuses is None or alarm.status in self.statuses)
            and (self.alarm_types is None or alarm.alarm_type in self.alarm_types)
        )


@dataclass(frozen=True, slots=True)
class Page:
    """One page of a sorted alarm list and where it sits in the whole."""

    items: tuple[Alarm, ...]
    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_previous: bool


def _sort_value(field: SortField) -> Callable[[Alarm], float | None]:
    match field:
        case SortField.START_TIME:
            return lambda alarm: alarm.start_time.timestamp()
        case SortField.SEVERITY:
            return lambda alarm: alarm.severity.rank
        case SortField.PRIORITY:
            return lambda alarm: alarm.priority
        case SortField.ACK_DELAY_SECONDS:
            return lambda alarm: alarm.ack_delay_seconds
        case SortField.DURATION_SECONDS:
            return lambda alarm: alarm.duration_seconds


def sort_alarms(alarms: Sequence[Alarm], field: SortField, order: SortOrder) -> list[Alarm]:
    """Sort alarms by ``field``; alarms without a value always come last.

    Ties are broken by alarm identifier in the direction of the sort, which
    makes the order total and therefore stable across pages.
    """
    value_of = _sort_value(field)
    descending = order is SortOrder.DESC
    valued = [(value, alarm) for alarm in alarms if (value := value_of(alarm)) is not None]
    unvalued = [alarm for alarm in alarms if value_of(alarm) is None]
    valued.sort(key=lambda pair: (pair[0], pair[1].alarm_id), reverse=descending)
    unvalued.sort(key=lambda alarm: alarm.alarm_id, reverse=descending)
    return [alarm for _, alarm in valued] + unvalued


def paginate(alarms: Sequence[Alarm], page: int, page_size: int) -> Page:
    """Cut page number ``page`` (counting from 1) out of ``alarms``.

    A page beyond the last one is empty rather than an error, so a client can
    read until it gets an empty page.
    """
    total_items = len(alarms)
    total_pages = math.ceil(total_items / page_size)
    first = (page - 1) * page_size
    return Page(
        items=tuple(alarms[first : first + page_size]),
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_previous=page > 1,
    )


class AlarmRepository:
    """Read access to the assets and alarms of one dataset."""

    def __init__(self, dataset: Dataset) -> None:
        self._dataset = dataset
        self._assets_by_id = {asset.asset_id: asset for asset in dataset.assets}
        self._alarms_by_id = {alarm.alarm_id: alarm for alarm in dataset.alarms}
        self._start_times = [alarm.start_time for alarm in dataset.alarms]
        by_asset: defaultdict[str, list[Alarm]] = defaultdict(list)
        for alarm in dataset.alarms:
            by_asset[alarm.asset_id].append(alarm)
        self._alarms_by_asset = {asset_id: tuple(alarms) for asset_id, alarms in by_asset.items()}

    @property
    def dataset(self) -> Dataset:
        """The dataset this repository reads."""
        return self._dataset

    def get_asset(self, asset_id: str) -> Asset:
        """Return the asset with the given identifier.

        Raises:
            AssetNotFoundError: If there is no such asset.
        """
        try:
            return self._assets_by_id[asset_id]
        except KeyError:
            raise AssetNotFoundError(asset_id) from None

    def search_assets(
        self,
        query: str,
        *,
        site: str | None = None,
        unit: str | None = None,
        asset_type: str | None = None,
        limit: int,
    ) -> AssetSearchResult:
        """Search the catalogue; see ``asset_search.search_assets``."""
        return search_assets(
            self._dataset.assets, query, site=site, unit=unit, asset_type=asset_type, limit=limit
        )

    def get_alarm(self, alarm_id: str) -> Alarm:
        """Return the alarm with the given identifier.

        Raises:
            AlarmNotFoundError: If there is no such alarm.
        """
        try:
            return self._alarms_by_id[alarm_id]
        except KeyError:
            raise AlarmNotFoundError(alarm_id) from None

    def find_alarms(self, criteria: AlarmFilter) -> list[Alarm]:
        """Return the alarms that meet ``criteria``, ordered by start time."""
        alarms = self._dataset.alarms
        first = (
            0
            if criteria.start_time is None
            else bisect_left(self._start_times, criteria.start_time)
        )
        last = (
            len(alarms)
            if criteria.end_time is None
            else bisect_left(self._start_times, criteria.end_time)
        )
        return [alarm for alarm in alarms[first:last] if criteria.matches(alarm)]

    def list_alarms(
        self,
        criteria: AlarmFilter,
        *,
        sort_by: SortField,
        sort_order: SortOrder,
        page: int,
        page_size: int,
    ) -> Page:
        """Return one page of the alarms that meet ``criteria``, sorted as asked."""
        return paginate(
            sort_alarms(self.find_alarms(criteria), sort_by, sort_order), page, page_size
        )

    def alarms_of_asset(self, asset_id: str) -> tuple[Alarm, ...]:
        """Return every alarm of one asset, ordered by start time."""
        return self._alarms_by_asset.get(asset_id, ())

    def occurrences_of(self, alarm: Alarm) -> tuple[Alarm, ...]:
        """Return every occurrence of the same alarm on the same asset."""
        return tuple(
            other
            for other in self.alarms_of_asset(alarm.asset_id)
            if other.alarm_name == alarm.alarm_name
        )
