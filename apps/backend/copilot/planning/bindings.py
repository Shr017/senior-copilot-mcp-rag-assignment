"""Bindings: how a plan step refers to the output of an earlier step.

A binding is written ``{{step_id: expression}}`` where ``expression`` is a
JMESPath query over that step's output, for example::

    {{s1: results[0].asset_id}}
    {{s4: max_by(items[?ok], &output.priority_score).output.alarm_id}}

JMESPath can select, filter, slice and aggregate, which is everything a plan
needs to pass data from one tool to the next. It cannot execute code, so a
plan produced by a language model stays inert data.

Resolution rules:

* A string that is exactly one binding resolves to the native JSON value, so
  a list stays a list and a number stays a number.
* A string that mixes text and bindings resolves to text; lists are joined
  with ", ".
* A binding that resolves to nothing is an error. A step must not run with a
  silently missing argument.
"""

import re
from collections.abc import Callable, Mapping
from typing import Any

import jmespath
from jmespath.exceptions import JMESPathError

_BINDING = re.compile(r"\{\{\s*([A-Za-z][A-Za-z0-9_]*)\s*:\s*(.+?)\s*\}\}", re.DOTALL)
_OPENING_BRACES = re.compile(r"\{{2,}")
_CLOSING_BRACES = re.compile(r"\}{2,}")
_LIST_SEPARATOR = ", "


class BindingError(Exception):
    """A binding could not be resolved."""


def find_references(value: Any) -> set[str]:
    """Return the scope names (step identifiers, or ``item``) referenced in ``value``."""
    references: set[str] = set()

    def collect(text: str) -> None:
        references.update(match.group(1) for match in _BINDING.finditer(text))

    _walk_strings(value, collect)
    return references


def find_invalid_expressions(value: Any) -> list[str]:
    """Return a message for every binding whose JMESPath expression does not compile."""
    problems: list[str] = []

    def check(text: str) -> None:
        for match in _BINDING.finditer(text):
            try:
                jmespath.compile(match.group(2))
            except JMESPathError as error:
                problems.append(f"invalid expression in {match.group(0)!r}: {error}")

    _walk_strings(value, check)
    return problems


def as_literal(text: str) -> str:
    """Return ``text`` so that no part of it can be read as a binding.

    Text typed by a person goes into a plan as data. Doubled braces in it are
    reduced to single ones, so it is searched for as written and never
    resolved against the results of other steps.
    """
    return _CLOSING_BRACES.sub("}", _OPENING_BRACES.sub("{", text))


def has_bindings(value: Any) -> bool:
    """Return True when ``value`` contains at least one binding."""
    return bool(find_references(value))


def is_single_binding(text: str) -> bool:
    """Return True when ``text`` is exactly one binding and nothing else."""
    return _sole_binding(text) is not None


def resolve(value: Any, scope: Mapping[str, Any]) -> Any:
    """Return ``value`` with every binding replaced by data from ``scope``.

    Args:
        value: A string, or any nesting of dicts and lists containing strings.
        scope: Maps a scope name to the data its expressions are evaluated on:
            step identifier to step output, and ``item`` to the current
            element inside a ``for_each`` step.

    Raises:
        BindingError: If a binding names an unknown scope, has an invalid
            expression, or resolves to nothing.
    """
    if isinstance(value, str):
        return _resolve_text(value, scope)
    if isinstance(value, Mapping):
        return {key: resolve(item, scope) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, scope) for item in value]
    return value


def _sole_binding(text: str) -> re.Match[str] | None:
    """Return the match when ``text`` consists of exactly one binding."""
    stripped = text.strip()
    matches = list(_BINDING.finditer(stripped))
    if len(matches) == 1 and matches[0].span() == (0, len(stripped)):
        return matches[0]
    return None


def _resolve_text(text: str, scope: Mapping[str, Any]) -> Any:
    sole = _sole_binding(text)
    if sole is not None:
        return _evaluate(sole, scope)
    return _BINDING.sub(lambda match: as_text(_evaluate(match, scope)), text)


def _evaluate(match: re.Match[str], scope: Mapping[str, Any]) -> Any:
    name, expression = match.group(1), match.group(2)
    if name not in scope:
        raise BindingError(f"{match.group(0)} refers to {name!r}, which has no output")
    try:
        result = jmespath.search(expression, scope[name])
    except JMESPathError as error:
        raise BindingError(f"{match.group(0)} could not be evaluated: {error}") from error
    if result is None:
        raise BindingError(f"{match.group(0)} resolved to nothing")
    return result


def as_text(value: Any) -> str:
    """Return ``value`` as it reads inside a sentence; a list becomes its items, comma-separated."""
    if isinstance(value, list):
        return _LIST_SEPARATOR.join(as_text(item) for item in value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _walk_strings(value: Any, visit: Callable[[str], None]) -> None:
    if isinstance(value, str):
        visit(value)
    elif isinstance(value, Mapping):
        for item in value.values():
            _walk_strings(item, visit)
    elif isinstance(value, list):
        for item in value:
            _walk_strings(item, visit)
