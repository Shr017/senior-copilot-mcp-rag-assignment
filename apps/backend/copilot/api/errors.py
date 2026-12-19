"""One error shape for every non-2xx response of the backend.

Whatever goes wrong, a client receives ``{"error": {"code", "message",
"details"}}``. Messages of unexpected failures are generic, so internal detail
never reaches a browser; the full exception is in the server log.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse

from opskit.logging import get_logger

logger = get_logger(__name__)

_CODES = {
    400: "BAD_REQUEST",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    503: "SERVICE_UNAVAILABLE",
}
_INTERNAL = "INTERNAL"


class ApiError(Exception):
    """A failure with an HTTP status and a message that is safe to show."""

    def __init__(
        self, status_code: int, message: str, code: str | None = None, details: Any = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.code = code or _CODES.get(status_code, _INTERNAL)
        self.details = details


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    """Return the JSON body of an error response."""
    return {"error": {"code": code, "message": message, "details": details}}


def install_error_handlers(app: FastAPI) -> None:
    """Register the handlers that give every failure the uniform shape."""

    async def api_error(_request: Request, error: Exception) -> JSONResponse:
        if not isinstance(error, ApiError):
            raise error
        return JSONResponse(
            error_body(error.code, error.message, error.details), status_code=error.status_code
        )

    async def http_error(_request: Request, error: Exception) -> JSONResponse:
        if not isinstance(error, StarletteHTTPException):
            raise error
        code = _CODES.get(error.status_code, _INTERNAL)
        return JSONResponse(error_body(code, str(error.detail)), status_code=error.status_code)

    async def validation_error(_request: Request, error: Exception) -> JSONResponse:
        if not isinstance(error, RequestValidationError):
            raise error
        details = [
            {"field": ".".join(str(part) for part in issue["loc"]), "message": issue["msg"]}
            for issue in error.errors()
        ]
        return JSONResponse(
            error_body("VALIDATION_ERROR", "The request is invalid.", details), status_code=422
        )

    async def unexpected_error(request: Request, _error: Exception) -> JSONResponse:
        logger.exception("request_crashed", path=request.url.path)
        return JSONResponse(
            error_body(_INTERNAL, "The server failed to handle the request."), status_code=500
        )

    app.add_exception_handler(ApiError, api_error)
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(Exception, unexpected_error)
