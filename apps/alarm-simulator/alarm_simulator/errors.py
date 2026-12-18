"""The errors the API reports and the single shape they are reported in.

Route handlers raise ``ApiError`` subclasses. The application turns each into
the uniform error body, so a client only ever has to parse one error format.
"""

from collections.abc import Mapping
from enum import StrEnum
from http import HTTPStatus
from types import MappingProxyType
from typing import Any, Final


class ErrorCode(StrEnum):
    """Machine-readable error codes of the API."""

    UNAUTHORIZED = "UNAUTHORIZED"
    NOT_FOUND = "NOT_FOUND"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    BAD_REQUEST = "BAD_REQUEST"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


_CODE_BY_STATUS: Final[Mapping[int, ErrorCode]] = {
    HTTPStatus.UNAUTHORIZED: ErrorCode.UNAUTHORIZED,
    HTTPStatus.NOT_FOUND: ErrorCode.NOT_FOUND,
    HTTPStatus.UNPROCESSABLE_ENTITY: ErrorCode.VALIDATION_ERROR,
    HTTPStatus.INTERNAL_SERVER_ERROR: ErrorCode.INTERNAL_ERROR,
}


def code_for_status(status_code: int) -> ErrorCode:
    """Return the error code that best describes an HTTP error status.

    Statuses without a code of their own fall into two groups: other client
    errors are a bad request, other server errors mean the service is
    unavailable.
    """
    known = _CODE_BY_STATUS.get(status_code)
    if known is not None:
        return known
    if status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
        return ErrorCode.SERVICE_UNAVAILABLE
    return ErrorCode.BAD_REQUEST


class ApiError(Exception):
    """An error to be reported to the client in the uniform error body."""

    status_code: int = HTTPStatus.INTERNAL_SERVER_ERROR
    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    headers: Mapping[str, str] = MappingProxyType({})

    def __init__(self, message: str, details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class UnauthorizedError(ApiError):
    """The request carries no bearer token or the wrong one."""

    status_code = HTTPStatus.UNAUTHORIZED
    code = ErrorCode.UNAUTHORIZED
    headers = MappingProxyType({"WWW-Authenticate": "Bearer"})


class NotFoundError(ApiError):
    """The addressed asset, alarm or calculation does not exist."""

    status_code = HTTPStatus.NOT_FOUND
    code = ErrorCode.NOT_FOUND


class BadRequestError(ApiError):
    """The request is well formed but cannot be served as asked."""

    status_code = HTTPStatus.BAD_REQUEST
    code = ErrorCode.BAD_REQUEST


class InvalidParameterError(ApiError):
    """A parameter holds a value that validation by type could not catch."""

    status_code = HTTPStatus.UNPROCESSABLE_ENTITY
    code = ErrorCode.VALIDATION_ERROR
