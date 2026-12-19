"""Extraction of the entities a request mentions.

The rule-based planner needs to know which asset, period, severity, site,
unit and KPI a request is about. These are found with explicit rules, so the
same request always yields the same entities. The language-model planner does
not use this module; it reads the request itself.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from opskit.timeutil import parse_iso

DEFAULT_WINDOW_DAYS = 30
# Ten years: far beyond any alarm history, and safely within date arithmetic.
MAX_WINDOW_DAYS = 3650

_DAYS_PER_UNIT = {"hour": 1 / 24, "day": 1, "week": 7, "month": 30, "quarter": 90, "year": 365}
_RELATIVE_COUNT = re.compile(
    r"\b(?:last|past|previous|over the last|in the last)\s+(\d{1,4})\s*"
    r"(hour|day|week|month|quarter|year)s?\b",
    re.IGNORECASE,
)
_RELATIVE_SINGLE = re.compile(
    r"\b(?:last|past|previous)\s+(hour|day|week|month|quarter|year)\b", re.IGNORECASE
)
_ISO_DATE = r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?Z?)?"
_BETWEEN = re.compile(
    rf"\b(?:between|from)\s+({_ISO_DATE})\s+(?:and|to|until)\s+({_ISO_DATE})", re.IGNORECASE
)
_SINCE = re.compile(rf"\bsince\s+({_ISO_DATE})", re.IGNORECASE)

_TAG = re.compile(r"\b[A-Z]{2,4}-\d{3}\b")
_TOKEN = re.compile(r"[A-Za-z]+|\d+")
_ASSET_NUMBER_DIGITS = (1, 4)
_MAX_NAME_WORDS = 5
_NAME_STOP_WORDS = frozenset(
    {
        "a", "about", "alarm", "alarms", "an", "and", "are", "asset", "at", "by", "called",
        "check", "do", "does", "explain", "find", "for", "from", "get", "give", "how", "in",
        "investigate", "is", "last", "list", "named", "of", "on", "over", "past", "previous",
        "show", "the", "to", "unit", "what", "why", "with",
    }
)  # fmt: skip
_PERIOD_WORDS = frozenset({"hour", "hours", "day", "days", "week", "weeks", "month", "months"})

_SEVERITY_RULES: tuple[tuple[re.Pattern[str], list[str]], ...] = (
    (re.compile(r"\bcritical\b", re.IGNORECASE), ["critical"]),
    (re.compile(r"\bhigh[- ]severity\b|\bsevere\b|\bhigh\b", re.IGNORECASE), ["high", "critical"]),
    (re.compile(r"\bmedium[- ]severity\b", re.IGNORECASE), ["medium"]),
    (re.compile(r"\blow[- ]severity\b", re.IGNORECASE), ["low"]),
)
_SITES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bnorth\s?plant\b", re.IGNORECASE), "NorthPlant"),
    (re.compile(r"\bsouth\s?plant\b", re.IGNORECASE), "SouthPlant"),
    (re.compile(r"\beast\s?refinery\b", re.IGNORECASE), "EastRefinery"),
)
_UNIT = re.compile(r"\bunit\s*(\d{1,2})\b", re.IGNORECASE)
_KPIS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"response efficiency|operator response", re.IGNORECASE),
        "operator_response_efficiency",
    ),
    (re.compile(r"flood index", re.IGNORECASE), "alarm_flood_index"),
    (re.compile(r"critical (alarm )?density", re.IGNORECASE), "critical_alarm_density"),
    (re.compile(r"nuisance (alarm )?score", re.IGNORECASE), "nuisance_alarm_score"),
)


@dataclass(frozen=True, slots=True)
class TimeWindow:
    """The period a request is about.

    ``explicit`` is False when the request named no period and the default
    was applied; the plan then says so in its assumptions.
    """

    start: datetime
    end: datetime
    explicit: bool


@dataclass(frozen=True, slots=True)
class Entities:
    """Everything the rule-based planner reads out of a request."""

    asset_query: str | None
    window: TimeWindow
    severities: list[str] | None
    site: str | None
    unit: str | None
    kpi: str | None


def extract_entities(message: str, now: datetime) -> Entities:
    """Return the entities mentioned in ``message``; periods are relative to ``now``."""
    return Entities(
        asset_query=extract_asset_query(message),
        window=extract_window(message, now),
        severities=_first_match(_SEVERITY_RULES, message),
        site=_first_match(_SITES, message),
        unit=_extract_unit(message),
        kpi=_first_match(_KPIS, message),
    )


def extract_window(message: str, now: datetime) -> TimeWindow:
    """Resolve the period named in ``message`` to absolute times.

    A period that cannot be resolved, such as a date that does not exist, is
    ignored and the next way of naming a period is tried. A relative period
    is limited to ``MAX_WINDOW_DAYS``.
    """
    between = _BETWEEN.search(message)
    if between is not None:
        start, end = _parse_date(between.group(1)), _parse_date(between.group(2))
        if start is not None and end is not None and start < end:
            return TimeWindow(start, end, explicit=True)
    since = _SINCE.search(message)
    if since is not None:
        start = _parse_date(since.group(1))
        if start is not None and start < now:
            return TimeWindow(start, now, explicit=True)
    counted = _RELATIVE_COUNT.search(message)
    if counted is not None:
        days = int(counted.group(1)) * _DAYS_PER_UNIT[counted.group(2).lower()]
        return TimeWindow(now - timedelta(days=min(days, MAX_WINDOW_DAYS)), now, explicit=True)
    single = _RELATIVE_SINGLE.search(message)
    if single is not None:
        days = _DAYS_PER_UNIT[single.group(1).lower()]
        return TimeWindow(now - timedelta(days=days), now, explicit=True)
    return TimeWindow(now - timedelta(days=DEFAULT_WINDOW_DAYS), now, explicit=False)


def _parse_date(text: str) -> datetime | None:
    """Return the moment ``text`` names, or None when no such date exists."""
    try:
        return parse_iso(text)
    except ValueError:
        return None


def extract_asset_query(message: str) -> str | None:
    """Return the asset a request names, as text suitable for an asset search.

    A plant tag such as ``BFP-101`` wins. Otherwise the name is taken to be
    the words leading up to an equipment number, as in "Boiler Feed Pump 101".
    Numbers that count a period ("90 days") or name a unit ("Unit 2") are not
    equipment numbers.
    """
    tag = _TAG.search(message)
    if tag is not None:
        return tag.group(0)
    tokens = _TOKEN.findall(message)
    for index, token in enumerate(tokens):
        if not _is_equipment_number(tokens, index):
            continue
        words: list[str] = []
        for previous in reversed(tokens[max(0, index - _MAX_NAME_WORDS) : index]):
            if not previous.isalpha() or previous.lower() in _NAME_STOP_WORDS:
                break
            words.insert(0, previous)
        if words:
            return " ".join([*words, token])
    return None


def _is_equipment_number(tokens: list[str], index: int) -> bool:
    token = tokens[index]
    low, high = _ASSET_NUMBER_DIGITS
    if not token.isdigit() or not low <= len(token) <= high:
        return False
    following = tokens[index + 1].lower() if index + 1 < len(tokens) else ""
    preceding = tokens[index - 1].lower() if index > 0 else ""
    return following not in _PERIOD_WORDS and preceding not in _NAME_STOP_WORDS


def _extract_unit(message: str) -> str | None:
    match = _UNIT.search(message)
    return f"Unit {int(match.group(1))}" if match is not None else None


def _first_match[ValueT](
    rules: tuple[tuple[re.Pattern[str], ValueT], ...], message: str
) -> ValueT | None:
    for pattern, value in rules:
        if pattern.search(message):
            return value
    return None
