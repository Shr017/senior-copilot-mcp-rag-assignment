"""The error taxonomy shared by every MCP tool.

A tool that fails raises ``ToolError``. The MCP toolkit turns it into an MCP
error result whose structured body the copilot can act on: ``code`` says what
went wrong, ``retryable`` says whether trying again could help.
"""

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Machine-readable reasons for a tool failure."""

    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    NOT_FOUND = "NOT_FOUND"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
    UPSTREAM_ERROR = "UPSTREAM_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_INVALID = "APPROVAL_INVALID"
    INTERNAL = "INTERNAL"


RETRYABLE_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.UPSTREAM_TIMEOUT,
        ErrorCode.UPSTREAM_UNAVAILABLE,
        ErrorCode.RATE_LIMITED,
    }
)


class ToolError(Exception):
    """A tool failure with a code the caller can branch on.

    Attributes:
        code: The reason for the failure.
        message: A human-readable explanation, safe to show to a user. It must
            never contain secrets or raw upstream response bodies.
        retryable: Whether the same call might succeed if repeated.
        upstream_status: The HTTP status of the source system, when one was
            received.
        attempts: How many times the source system was called before giving up.
        details: Optional structured detail, for example field-level
            validation messages.
    """

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        retryable: bool | None = None,
        upstream_status: int | None = None,
        attempts: int = 1,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = code in RETRYABLE_CODES if retryable is None else retryable
        self.upstream_status = upstream_status
        self.attempts = attempts
        self.details = details

    def to_payload(self) -> dict[str, Any]:
        """Return the JSON body placed in an MCP error result."""
        return {
            "code": self.code.value,
            "message": self.message,
            "retryable": self.retryable,
            "upstream_status": self.upstream_status,
            "details": self.details,
        }
