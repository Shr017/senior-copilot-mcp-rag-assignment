"""Exceptions raised by issue tracker back ends."""

from typing import ClassVar


class IssueTrackerError(Exception):
    """Base class for failures of the issue tracker.

    Attributes:
        message: Explanation that is safe to show to a user.
        status_code: HTTP status returned by the tracker, when there was one.
        attempts: Number of tries made before the error was raised.
    """

    retryable: ClassVar[bool] = False

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.attempts = 1


class IssueTrackerUnavailableError(IssueTrackerError):
    """The tracker could not be reached or answered with a server error."""

    retryable = True


class IssueTrackerRateLimitError(IssueTrackerError):
    """The tracker is rate limiting requests."""

    retryable = True


class IssueTrackerAuthenticationError(IssueTrackerError):
    """The tracker rejected the credentials or the token lacks permission."""


class IssueTrackerNotFoundError(IssueTrackerError):
    """The repository does not exist or is not visible to the token."""


class IssueTrackerValidationError(IssueTrackerError):
    """The tracker rejected the request as invalid."""
