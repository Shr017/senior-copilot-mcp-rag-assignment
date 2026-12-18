"""Tests for the tool error taxonomy."""

from opskit.errors import ErrorCode, ToolError


def test_transient_codes_are_retryable_by_default() -> None:
    assert ToolError(ErrorCode.UPSTREAM_TIMEOUT, "slow").retryable
    assert ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "down").retryable
    assert ToolError(ErrorCode.RATE_LIMITED, "busy").retryable


def test_permanent_codes_are_not_retryable_by_default() -> None:
    assert not ToolError(ErrorCode.NOT_FOUND, "missing").retryable
    assert not ToolError(ErrorCode.INVALID_ARGUMENT, "bad").retryable
    assert not ToolError(ErrorCode.UPSTREAM_ERROR, "500").retryable


def test_retryable_can_be_set_explicitly() -> None:
    assert ToolError(ErrorCode.UPSTREAM_ERROR, "flaky", retryable=True).retryable


def test_payload_carries_everything_a_caller_needs() -> None:
    error = ToolError(
        ErrorCode.UPSTREAM_ERROR,
        "Alarm API returned an error",
        upstream_status=500,
        details=[{"field": "page", "message": "must be positive"}],
    )

    assert error.to_payload() == {
        "code": "UPSTREAM_ERROR",
        "message": "Alarm API returned an error",
        "retryable": False,
        "upstream_status": 500,
        "details": [{"field": "page", "message": "must be positive"}],
    }
    assert str(error) == "Alarm API returned an error"
