"""Trace context that follows one user request across every hop.

A request entering the copilot is given a trace identifier. That identifier is
carried in MCP request metadata to each MCP server and from there in the
``trace_id`` header to the source system, so one value links the log lines of
every service that took part.

The context lives in a ``ContextVar`` so that concurrent requests in one
process never see each other's identifiers.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass

_TRACE_PREFIX = "trace-"
_REQUEST_PREFIX = "req-"


@dataclass(frozen=True, slots=True)
class TraceContext:
    """Identifiers attached to everything done on behalf of one request."""

    trace_id: str
    request_id: str | None = None
    conversation_id: str | None = None
    client_id: str | None = None
    metadata_tag: str | None = None

    def as_fields(self) -> dict[str, str]:
        """Return the identifiers that are set, for inclusion in a log line."""
        return {key: value for key, value in asdict(self).items() if value is not None}


_current: ContextVar[TraceContext | None] = ContextVar("opskit_trace_context", default=None)


def new_trace_id() -> str:
    """Return a fresh, globally unique trace identifier."""
    return f"{_TRACE_PREFIX}{uuid.uuid4().hex}"


def new_request_id() -> str:
    """Return a fresh, globally unique request identifier."""
    return f"{_REQUEST_PREFIX}{uuid.uuid4().hex}"


def current_trace() -> TraceContext | None:
    """Return the trace context bound to the running task, if any."""
    return _current.get()


@contextmanager
def bind_trace(context: TraceContext) -> Iterator[TraceContext]:
    """Bind ``context`` for the duration of a ``with`` block.

    The previous context is restored on exit, including when the block raises.
    """
    token = _current.set(context)
    try:
        yield context
    finally:
        _current.reset(token)
