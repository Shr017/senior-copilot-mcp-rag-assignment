"""Tests for plan bindings."""

from typing import Any

import pytest

from copilot.planning.bindings import (
    BindingError,
    find_invalid_expressions,
    find_references,
    has_bindings,
    resolve,
)

SCOPE: dict[str, Any] = {
    "s1": {
        "results": [
            {"asset_id": "AST-1001", "tag": "BFP-101", "asset_type": "pump", "match_score": 1.0},
            {"asset_id": "AST-1002", "tag": "BFP-102", "asset_type": "pump", "match_score": 0.8},
        ],
        "total": 2,
    },
    "s2": {
        "groups": [
            {"key": {"alarm_name": "Low Suction Pressure"}, "kpis": {"alarm_count": 22}},
            {"key": {"alarm_name": "Low Discharge Flow"}, "kpis": {"alarm_count": 14}},
            {"key": {"alarm_name": "High Bearing Temperature"}, "kpis": {"alarm_count": 11}},
        ]
    },
    "s3": {
        "items": [
            {"ok": True, "output": {"alarm_id": "ALM-1", "priority_score": 61.5}},
            {"ok": False, "error": {"code": "NOT_FOUND"}},
            {"ok": True, "output": {"alarm_id": "ALM-3", "priority_score": 88.0}},
        ]
    },
    "empty": {"results": []},
}


def test_whole_binding_keeps_the_native_type() -> None:
    assert resolve("{{s1: results[0].asset_id}}", SCOPE) == "AST-1001"
    assert resolve("{{s1: total}}", SCOPE) == 2
    assert resolve("{{s1: results[0].match_score}}", SCOPE) == 1.0
    assert resolve("{{s1: results[*].asset_id}}", SCOPE) == ["AST-1001", "AST-1002"]


def test_whole_binding_tolerates_surrounding_whitespace() -> None:
    assert resolve("  {{ s1 : total }}  ", SCOPE) == 2


def test_embedded_bindings_are_interpolated_as_text() -> None:
    text = "{{s1: results[0].asset_type}} troubleshooting for {{s2: groups[:2].key.alarm_name}}"

    assert resolve(text, SCOPE) == (
        "pump troubleshooting for Low Suction Pressure, Low Discharge Flow"
    )


def test_expressions_can_slice_filter_and_aggregate() -> None:
    assert resolve("{{s2: groups[?kpis.alarm_count > `12`].key.alarm_name}}", SCOPE) == [
        "Low Suction Pressure",
        "Low Discharge Flow",
    ]
    assert resolve("{{s3: max_by(items[?ok], &output.priority_score).output.alarm_id}}", SCOPE) == (
        "ALM-3"
    )
    assert resolve("{{s2: sum(groups[].kpis.alarm_count)}}", SCOPE) == 47


def test_nested_structures_are_resolved_throughout() -> None:
    arguments = {
        "asset_ids": ["{{s1: results[0].asset_id}}"],
        "time_range": {"start_time": "2026-04-02T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"},
        "lag_window_minutes": 15,
        "include_related": True,
    }

    assert resolve(arguments, SCOPE) == {
        "asset_ids": ["AST-1001"],
        "time_range": {"start_time": "2026-04-02T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"},
        "lag_window_minutes": 15,
        "include_related": True,
    }


def test_item_scope_refers_to_the_current_element() -> None:
    scope = {**SCOPE, "item": {"alarm_id": "ALM-7"}}

    assert resolve({"alarm_id": "{{item: alarm_id}}"}, scope) == {"alarm_id": "ALM-7"}


def test_text_without_bindings_is_returned_unchanged() -> None:
    assert resolve("plain text with {braces} and : colons", SCOPE) == (
        "plain text with {braces} and : colons"
    )


def test_booleans_and_numbers_are_rendered_in_text() -> None:
    assert resolve("ok={{s3: items[0].ok}} total={{s1: total}}", SCOPE) == "ok=true total=2"


def test_binding_that_resolves_to_nothing_is_an_error() -> None:
    with pytest.raises(BindingError, match="resolved to nothing"):
        resolve("{{empty: results[0].asset_id}}", SCOPE)


def test_embedded_binding_that_resolves_to_nothing_is_an_error() -> None:
    with pytest.raises(BindingError, match="resolved to nothing"):
        resolve("asset {{empty: results[0].asset_id}} alarms", SCOPE)


def test_unknown_scope_is_an_error() -> None:
    with pytest.raises(BindingError, match="'s9', which has no output"):
        resolve("{{s9: anything}}", SCOPE)


def test_invalid_expression_is_an_error_at_resolution() -> None:
    with pytest.raises(BindingError, match="could not be evaluated"):
        resolve("{{s1: results[}}", SCOPE)


def test_empty_list_is_a_value_not_nothing() -> None:
    assert resolve("{{empty: results}}", SCOPE) == []


def test_references_are_collected_from_nested_values() -> None:
    step = {
        "arguments": {"a": "{{s1: x}}", "b": ["{{s2: y}} and {{s1: z}}", 3]},
        "query": "{{item: name}}",
    }

    assert find_references(step) == {"s1", "s2", "item"}
    assert has_bindings(step)
    assert not has_bindings({"a": "literal", "b": [1, 2]})


def test_invalid_expressions_are_reported_without_resolving() -> None:
    problems = find_invalid_expressions({"a": "{{s1: results[}}", "b": "{{s1: results[0]}}"})

    assert len(problems) == 1
    assert "{{s1: results[}}" in problems[0]
