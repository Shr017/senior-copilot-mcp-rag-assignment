"""Per-request context: trace metadata, the uniform error body and the request log.

Every response of the service, successful or not, carries the same metadata:
the caller's trace identifier, client identifier and metadata tag, and a
request identifier assigned here. The middleware in this module establishes
that metadata before anything else runs, so that even a fault-injected or
failed request is traceable.
"""

import time
from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Final

from fastapi.encoders import jsonable_encoder
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from alarm_simulator.errors import ErrorCode
from alarm_simulator.schemas.common import ErrorDetail, ErrorResponse, Meta
from opskit.logging import get_logger
from opskit.timeutil import utc_now
from opskit.tracing import TraceContext, bind_trace, new_request_id, new_trace_id

TRACE_HEADER: Final = "trace_id"
CLIENT_HEADER: Final = "x-client-id"
METADATA_TAG_HEADER: Final = "x-metadata-tag"
REQUEST_ID_HEADER: Final = "x-request-id"
INTERNAL_ERROR_MESSAGE: Final = "An unexpected error occurred."
_MILLISECONDS_PER_SECOND: Final = 1000

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RequestContext:
    """The identifiers that tie one request to its logs and its response."""

    trace_id: str
    client_id: str | None
    metadata_tag: str | None
    request_id: str

    @classmethod
    def from_headers(cls, headers: Mapping[str, str]) -> "RequestContext":
        """Read the caller's identifiers, generating what the caller left out."""
        return cls(
            trace_id=_header(headers, TRACE_HEADER) or new_trace_id(),
            client_id=_header(headers, CLIENT_HEADER),
            metadata_tag=_header(headers, METADATA_TAG_HEADER),
            request_id=new_request_id(),
        )

    def response_headers(self) -> dict[str, str]:
        """Return the headers that echo this context to the caller."""
        headers = {TRACE_HEADER: self.trace_id, REQUEST_ID_HEADER: self.request_id}
        if self.client_id is not None:
            headers[CLIENT_HEADER] = self.client_id
        if self.metadata_tag is not None:
            headers[METADATA_TAG_HEADER] = self.metadata_tag
        return headers

    def trace_context(self) -> TraceContext:
        """Return the trace context to bind for logging."""
        return TraceContext(
            trace_id=self.trace_id,
            request_id=self.request_id,
            client_id=self.client_id,
            metadata_tag=self.metadata_tag,
        )


def _header(headers: Mapping[str, str], name: str) -> str | None:
    """Return a header value, treating a blank value as absent."""
    value = headers.get(name, "").strip()
    return value or None


def request_context(request: Request) -> RequestContext:
    """Return the context that the middleware attached to ``request``."""
    context = request.state.context
    if not isinstance(context, RequestContext):
        raise TypeError("RequestContextMiddleware has not processed this request")
    return context


def build_meta(request: Request) -> Meta:
    """Build the ``meta`` object for a response to ``request``."""
    context = request_context(request)
    return Meta(
        trace_id=context.trace_id,
        client_id=context.client_id,
        metadata_tag=context.metadata_tag,
        request_id=context.request_id,
        generated_at=utc_now(),
    )


def error_response(
    request: Request,
    status_code: int,
    code: ErrorCode,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build an error response in the uniform error shape."""
    body = ErrorResponse(
        error=ErrorDetail(code=code.value, message=message, details=details),
        meta=build_meta(request),
    )
    return JSONResponse(
        status_code=status_code, content=jsonable_encoder(body), headers=dict(headers or {})
    )


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Outermost middleware: context, trace headers, last-resort errors, request log.

    It wraps everything else, so the trace headers are echoed and one log line
    is written for every request, including those that end in an error.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Serve one request inside its trace context."""
        context = RequestContext.from_headers(request.headers)
        request.state.context = context
        started = time.perf_counter()
        with bind_trace(context.trace_context()):
            try:
                response = await call_next(request)
            except Exception:
                logger.exception("unhandled_error", method=request.method, path=request.url.path)
                response = error_response(
                    request,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    ErrorCode.INTERNAL_ERROR,
                    INTERNAL_ERROR_MESSAGE,
                )
            for name, value in context.response_headers().items():
                response.headers[name] = value
            logger.info(
                "http_request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round((time.perf_counter() - started) * _MILLISECONDS_PER_SECOND, 2),
            )
        return response
