"""Screening of tool results before they are shown to a language model.

Most of what a tool returns is numbers, identifiers and names from plant
systems. Some of it is free text that a person once typed: the body of an
issue, the findings of a work order. Such text is as untrusted as a document,
so it is screened the same way before it may enter a prompt.
"""

from collections.abc import Callable
from typing import Any

type TextScreen = Callable[[str], list[str]]
"""Returns the names of the rules a text triggers; an empty list means it is clean."""

WITHHELD_TEXT = "[withheld: instruction-like text]"


def screen_value(value: Any, screen: TextScreen) -> tuple[Any, int]:
    """Return ``value`` with instruction-like text replaced, and how many texts were replaced.

    Dictionaries and lists are walked; every string in them is screened. The
    input is not modified.
    """
    if isinstance(value, str):
        return (WITHHELD_TEXT, 1) if screen(value) else (value, 0)
    if isinstance(value, dict):
        screened_items = {key: screen_value(item, screen) for key, item in value.items()}
        return (
            {key: item for key, (item, _count) in screened_items.items()},
            sum(count for _item, count in screened_items.values()),
        )
    if isinstance(value, list):
        screened = [screen_value(item, screen) for item in value]
        return [item for item, _count in screened], sum(count for _item, count in screened)
    return value, 0


def trust_all(_text: str) -> list[str]:
    """A screen that finds nothing; for synthesizers that never build a prompt."""
    return []
