"""Bounding the size of evidence placed in a prompt.

Tool results can be large: a page of alarms is hundreds of records. A model
does not need all of them to write an answer, and an unbounded prompt is slow
and costly. ``compact`` keeps the structure of a value and cuts its bulk,
leaving a visible note wherever something was removed so the model knows the
data is partial.
"""

from typing import Any

DEFAULT_MAX_ITEMS = 8
DEFAULT_MAX_TEXT = 500
DEFAULT_MAX_DEPTH = 6
_TRUNCATED_DEPTH = "[nested data omitted]"


def compact(
    value: Any,
    *,
    max_items: int = DEFAULT_MAX_ITEMS,
    max_text: int = DEFAULT_MAX_TEXT,
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> Any:
    """Return a copy of ``value`` with long lists and long strings shortened.

    Lists keep their first ``max_items`` elements followed by a note counting
    the rest. Strings keep their first ``max_text`` characters. Nesting beyond
    ``max_depth`` is replaced by a note.
    """
    if max_depth <= 0:
        return _TRUNCATED_DEPTH
    if isinstance(value, dict):
        return {
            key: compact(item, max_items=max_items, max_text=max_text, max_depth=max_depth - 1)
            for key, item in value.items()
        }
    if isinstance(value, list):
        kept = [
            compact(item, max_items=max_items, max_text=max_text, max_depth=max_depth - 1)
            for item in value[:max_items]
        ]
        if len(value) > max_items:
            kept.append(f"[{len(value) - max_items} more item(s) omitted]")
        return kept
    if isinstance(value, str) and len(value) > max_text:
        return f"{value[:max_text]}... [{len(value) - max_text} more character(s) omitted]"
    return value
