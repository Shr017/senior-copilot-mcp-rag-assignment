"""Structured JSON logging on the standard library ``logging`` module.

Each log record becomes one JSON object on standard error. Standard error is
used, not standard output, because an MCP server running over stdio owns
standard output for the protocol itself.

A log line always has ``timestamp``, ``level``, ``service``, ``logger`` and
``event``. The identifiers of the active trace context are added
automatically, followed by the fields given by the caller. Everything passes
through the redaction filter before it is written.
"""

import json
import logging
import sys
from typing import Any, Final

from opskit.redaction import redact
from opskit.timeutil import to_iso, utc_now
from opskit.tracing import current_trace

_FIELDS_ATTRIBUTE: Final = "event_fields"
_RESERVED_KEYS: Final = frozenset({"timestamp", "level", "service", "logger", "event"})
_NOISY_LOGGERS: Final = ("httpx", "httpx2", "httpcore", "openai")


class JsonLogFormatter(logging.Formatter):
    """Render a log record as a single line of JSON."""

    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        """Build the JSON line for ``record``."""
        entry: dict[str, Any] = {
            "timestamp": to_iso(utc_now()),
            "level": record.levelname,
            "service": self._service,
            "logger": record.name,
            "event": record.getMessage(),
        }
        trace = current_trace()
        if trace is not None:
            entry.update(trace.as_fields())
        fields = getattr(record, _FIELDS_ATTRIBUTE, None)
        if isinstance(fields, dict):
            for key, value in fields.items():
                entry[f"field_{key}" if key in _RESERVED_KEYS else key] = value
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(redact(entry), default=str, separators=(",", ":"))


class EventLogger:
    """A logger whose calls name an event and attach fields to it.

    Usage::

        logger = get_logger(__name__)
        logger.info("tool_call_completed", tool="search_assets", duration_ms=12.4)

    The event name is a stable, greppable identifier. Variable data goes in
    the fields, never into the event name.
    """

    def __init__(self, logger: logging.Logger) -> None:
        self._logger = logger

    def debug(self, event: str, **fields: Any) -> None:
        """Log ``event`` at DEBUG level."""
        self._log(logging.DEBUG, event, fields)

    def info(self, event: str, **fields: Any) -> None:
        """Log ``event`` at INFO level."""
        self._log(logging.INFO, event, fields)

    def warning(self, event: str, **fields: Any) -> None:
        """Log ``event`` at WARNING level."""
        self._log(logging.WARNING, event, fields)

    def error(self, event: str, **fields: Any) -> None:
        """Log ``event`` at ERROR level."""
        self._log(logging.ERROR, event, fields)

    def exception(self, event: str, **fields: Any) -> None:
        """Log ``event`` at ERROR level with the active exception's traceback."""
        self._logger.error(event, exc_info=True, extra={_FIELDS_ATTRIBUTE: fields})

    def _log(self, level: int, event: str, fields: dict[str, Any]) -> None:
        if self._logger.isEnabledFor(level):
            self._logger.log(level, event, extra={_FIELDS_ATTRIBUTE: fields})


def configure_logging(service: str, level: str = "INFO") -> None:
    """Install the JSON formatter on the root logger.

    Called once at process start by each service entry point. Calling it again
    replaces the previous handler, which keeps test runs from stacking
    handlers.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter(service))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    # HTTP libraries log every request at INFO. The services already log each
    # call once, with trace identifiers, so the duplicates are silenced.
    for noisy in _NOISY_LOGGERS:
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> EventLogger:
    """Return the event logger for a module; pass ``__name__``."""
    return EventLogger(logging.getLogger(name))
