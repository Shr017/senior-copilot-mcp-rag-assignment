"""Exceptions raised by the Alarm Management API client.

One class per kind of failure, so callers can map each to the right reaction.
Whether a failure is worth retrying is a property of its class.
"""

from typing import Any, ClassVar


class AlarmApiError(Exception):
    """Base class for every failure of a call to the Alarm Management API.

    Attributes:
        message: Explanation that is safe to show to a user.
        status_code: HTTP status returned by the API, when a response arrived.
        details: Field-level detail supplied by the API, when present.
        attempts: Number of tries made before the error was raised.
    """

    retryable: ClassVar[bool] = False

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details
        self.attempts = 1


class AlarmApiTimeoutError(AlarmApiError):
    """The API did not answer within the configured timeout."""

    retryable = True


class AlarmApiConnectionError(AlarmApiError):
    """The API could not be reached at all."""

    retryable = True


class AlarmApiUnavailableError(AlarmApiError):
    """The API answered 502, 503 or 504: it is temporarily unable to serve."""

    retryable = True


class AlarmApiRateLimitError(AlarmApiError):
    """The API answered 429: too many requests."""

    retryable = True


class AlarmApiAuthenticationError(AlarmApiError):
    """The API rejected the credentials (401 or 403)."""


class AlarmApiNotFoundError(AlarmApiError):
    """The requested asset, alarm or calculation does not exist (404)."""


class AlarmApiValidationError(AlarmApiError):
    """The API rejected the request as invalid (400 or 422)."""


class AlarmApiServerError(AlarmApiError):
    """The API failed with an unexpected server error."""


class AlarmApiProtocolError(AlarmApiError):
    """The API answered with something that does not match its contract."""
