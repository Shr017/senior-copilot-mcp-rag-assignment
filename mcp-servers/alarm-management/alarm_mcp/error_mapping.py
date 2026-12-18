"""Translation of Alarm API failures into MCP tool errors.

The connector speaks in terms of HTTP and transport failures. An MCP client
needs to know something simpler: what kind of failure it was, and whether the
same call could succeed if repeated. This module is the boundary between the
two vocabularies.
"""

from connectors.alarm_api.errors import (
    AlarmApiAuthenticationError,
    AlarmApiConnectionError,
    AlarmApiError,
    AlarmApiNotFoundError,
    AlarmApiRateLimitError,
    AlarmApiTimeoutError,
    AlarmApiUnavailableError,
    AlarmApiValidationError,
)
from opskit.errors import ErrorCode, ToolError

_CODE_BY_ERROR: tuple[tuple[type[AlarmApiError], ErrorCode], ...] = (
    (AlarmApiTimeoutError, ErrorCode.UPSTREAM_TIMEOUT),
    (AlarmApiConnectionError, ErrorCode.UPSTREAM_UNAVAILABLE),
    (AlarmApiUnavailableError, ErrorCode.UPSTREAM_UNAVAILABLE),
    (AlarmApiRateLimitError, ErrorCode.RATE_LIMITED),
    (AlarmApiAuthenticationError, ErrorCode.UNAUTHENTICATED),
    (AlarmApiNotFoundError, ErrorCode.NOT_FOUND),
    (AlarmApiValidationError, ErrorCode.INVALID_ARGUMENT),
)


def to_tool_error(error: AlarmApiError) -> ToolError:
    """Return the tool error that represents ``error`` to an MCP client.

    Failures without a more specific mapping, such as an unexpected 500 or a
    response that breaks the contract, become ``UPSTREAM_ERROR``.
    """
    code = next(
        (mapped for error_type, mapped in _CODE_BY_ERROR if isinstance(error, error_type)),
        ErrorCode.UPSTREAM_ERROR,
    )
    return ToolError(
        code,
        error.message,
        upstream_status=error.status_code,
        attempts=error.attempts,
        details=error.details,
    )
