"""Tests for the trace context."""

import pytest

from opskit.tracing import (
    TraceContext,
    bind_trace,
    current_trace,
    new_request_id,
    new_trace_id,
)


def test_no_trace_is_bound_by_default() -> None:
    assert current_trace() is None


def test_bind_trace_sets_and_restores_context() -> None:
    context = TraceContext(trace_id="trace-1")

    with bind_trace(context) as bound:
        assert bound is context
        assert current_trace() is context

    assert current_trace() is None


def test_bind_trace_restores_context_when_block_raises() -> None:
    def fail_inside_trace() -> None:
        with bind_trace(TraceContext(trace_id="trace-1")):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        fail_inside_trace()

    assert current_trace() is None


def test_nested_bindings_restore_the_outer_context() -> None:
    outer = TraceContext(trace_id="outer")
    inner = TraceContext(trace_id="inner")

    with bind_trace(outer):
        with bind_trace(inner):
            assert current_trace() is inner
        assert current_trace() is outer


def test_as_fields_omits_unset_identifiers() -> None:
    context = TraceContext(trace_id="trace-1", conversation_id="conv-9")

    assert context.as_fields() == {"trace_id": "trace-1", "conversation_id": "conv-9"}


def test_generated_identifiers_are_unique_and_prefixed() -> None:
    assert new_trace_id().startswith("trace-")
    assert new_request_id().startswith("req-")
    assert new_trace_id() != new_trace_id()
