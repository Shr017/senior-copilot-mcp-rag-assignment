"""Tests for structured JSON logging."""

import json
import logging

import pytest

from opskit.logging import JsonLogFormatter, configure_logging, get_logger
from opskit.redaction import MASK
from opskit.tracing import TraceContext, bind_trace

LOGGER_NAME = "opskit.tests.logging"


@pytest.fixture
def captured(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    return caplog


def render(record: logging.LogRecord) -> dict[str, object]:
    line = JsonLogFormatter("test-service").format(record)
    assert "\n" not in line
    parsed = json.loads(line)
    assert isinstance(parsed, dict)
    return parsed


def test_line_has_the_standard_fields(captured: pytest.LogCaptureFixture) -> None:
    get_logger(LOGGER_NAME).info("tool_call_completed", tool="search_assets", duration_ms=12.5)

    entry = render(captured.records[-1])

    assert entry["level"] == "INFO"
    assert entry["service"] == "test-service"
    assert entry["logger"] == LOGGER_NAME
    assert entry["event"] == "tool_call_completed"
    assert entry["tool"] == "search_assets"
    assert entry["duration_ms"] == 12.5
    assert str(entry["timestamp"]).endswith("Z")


def test_trace_identifiers_are_added_automatically(captured: pytest.LogCaptureFixture) -> None:
    with bind_trace(TraceContext(trace_id="trace-7", request_id="req-7")):
        get_logger(LOGGER_NAME).info("step_started")
        entry = render(captured.records[-1])

    assert entry["trace_id"] == "trace-7"
    assert entry["request_id"] == "req-7"


def test_secrets_in_fields_are_redacted(captured: pytest.LogCaptureFixture) -> None:
    get_logger(LOGGER_NAME).warning(
        "upstream_call", authorization="Bearer demo-token", note="used Bearer demo-token"
    )

    entry = render(captured.records[-1])

    assert entry["authorization"] == MASK
    assert "demo-token" not in json.dumps(entry)


def test_caller_fields_cannot_overwrite_standard_fields(
    captured: pytest.LogCaptureFixture,
) -> None:
    get_logger(LOGGER_NAME).info("event_name", level="custom", service="other")

    entry = render(captured.records[-1])

    assert entry["level"] == "INFO"
    assert entry["service"] == "test-service"
    assert entry["field_level"] == "custom"
    assert entry["field_service"] == "other"


def test_exception_includes_traceback(captured: pytest.LogCaptureFixture) -> None:
    try:
        raise ValueError("bad value")
    except ValueError:
        get_logger(LOGGER_NAME).exception("operation_failed", step="s1")

    entry = render(captured.records[-1])

    assert entry["level"] == "ERROR"
    assert "ValueError: bad value" in str(entry["exception"])
    assert entry["step"] == "s1"


def test_each_level_is_emitted(captured: pytest.LogCaptureFixture) -> None:
    logger = get_logger(LOGGER_NAME)

    logger.debug("d")
    logger.info("i")
    logger.warning("w")
    logger.error("e")

    assert [record.levelname for record in captured.records] == [
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
    ]


def test_disabled_levels_are_not_emitted(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger=LOGGER_NAME)

    get_logger(LOGGER_NAME).info("ignored")

    assert caplog.records == []


def test_configure_logging_installs_one_json_handler() -> None:
    root = logging.getLogger()
    previous_handlers = list(root.handlers)
    previous_level = root.level
    try:
        configure_logging("svc", "debug")
        configure_logging("svc", "info")

        assert len(root.handlers) == 1
        assert isinstance(root.handlers[0].formatter, JsonLogFormatter)
        assert root.level == logging.INFO
    finally:
        root.handlers[:] = previous_handlers
        root.setLevel(previous_level)
