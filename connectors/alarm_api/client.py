"""HTTP client for the Alarm Management API.

The client is the only code that knows the API's paths, headers and error
shape. Every call:

* authenticates with the bearer token,
* carries the trace headers ``trace_id`` and, when the caller set them,
  ``x-client-id`` and ``x-metadata-tag``, so the source system's logs can be
  joined to ours,
* is bounded by a timeout,
* is retried with backoff on timeouts, connection failures and 429, 502, 503
  and 504 responses. No operation changes plant data, so a retry is safe; the
  worst a repeated calculation request leaves behind is an unused calculation,
* returns a typed model, or raises a specific ``AlarmApiError``.
"""

import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote

import anyio
import httpx
from pydantic import BaseModel, ValidationError

from connectors.alarm_api.errors import (
    AlarmApiAuthenticationError,
    AlarmApiConnectionError,
    AlarmApiError,
    AlarmApiNotFoundError,
    AlarmApiProtocolError,
    AlarmApiRateLimitError,
    AlarmApiServerError,
    AlarmApiTimeoutError,
    AlarmApiUnavailableError,
    AlarmApiValidationError,
)
from connectors.alarm_api.request_models import (
    MAX_PAGE_SIZE,
    AlarmCorrelationRequest,
    AlarmListRequest,
    AlarmSummaryRequest,
    AlarmTrendsRequest,
    AssetSearchRequest,
    ExecuteCalculationRequest,
    FloodAnalysisRequest,
    GenerateCalculationRequest,
    OperatorRecommendationsRequest,
    RationalizationRequest,
)
from connectors.alarm_api.response_models import (
    Alarm,
    AlarmCorrelation,
    AlarmDetails,
    AlarmPage,
    AlarmSummary,
    AlarmTrends,
    AssetMetadata,
    AssetSearchResult,
    CalculationResult,
    FloodAnalysis,
    GeneratedCalculation,
    KpiDefinitions,
    OperatorRecommendations,
    PriorityScore,
    RationalizationCandidates,
    SystemStatus,
)
from opskit.logging import get_logger
from opskit.retry import Retryer, RetryPolicy, Sleep
from opskit.timeutil import elapsed_ms, to_iso
from opskit.tracing import TraceContext

logger = get_logger(__name__)

TRACE_ID_HEADER = "trace_id"
CLIENT_ID_HEADER = "x-client-id"
METADATA_TAG_HEADER = "x-metadata-tag"

DEFAULT_TIMEOUT_SECONDS = 10.0
_MAX_ERROR_MESSAGE_LENGTH = 300
_UNAVAILABLE_STATUSES = frozenset({502, 503, 504})
_VALIDATION_STATUSES = frozenset({400, 422})
_AUTHENTICATION_STATUSES = frozenset({401, 403})
_NOT_FOUND = 404
_RATE_LIMITED = 429
_FIRST_ERROR_STATUS = 400
_UNADDRESSABLE_SEGMENTS = frozenset({"", ".", ".."})


@dataclass(frozen=True, slots=True)
class ApiResponse[ModelT]:
    """A parsed API response together with how the call went.

    Attributes:
        data: The response body as a typed model.
        status_code: HTTP status of the final response.
        attempts: Number of tries it took, 1 when nothing was retried.
        trace_id: The trace identifier echoed by the API.
    """

    data: ModelT
    status_code: int
    attempts: int
    trace_id: str | None


@dataclass(frozen=True, slots=True)
class AlarmCollection:
    """Alarms gathered across several pages.

    ``truncated`` is True when the server holds more matching alarms than the
    caller's cap allowed to be fetched; ``total_items`` is always the full
    count reported by the server.
    """

    alarms: list[Alarm]
    total_items: int
    pages_fetched: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class _RawResponse:
    body: dict[str, Any]
    status_code: int


class AlarmApiClient:
    """Typed, resilient access to the Alarm Management API."""

    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        client_id: str,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        retry_policy: RetryPolicy | None = None,
        http_client: httpx.AsyncClient | None = None,
        sleep: Sleep = anyio.sleep,
    ) -> None:
        """Create the client.

        Args:
            base_url: Root URL of the API, without a trailing path.
            token: Bearer token. Held in memory only; never logged.
            client_id: Value of the ``x-client-id`` header when the trace
                context carries none.
            timeout_seconds: Upper bound for one HTTP request.
            retry_policy: Backoff schedule for retryable failures.
            http_client: An existing HTTP client to use. When omitted the
                client creates its own and closes it in ``aclose``.
            sleep: Awaitable used between retries; replaced in tests.
        """
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._client_id = client_id
        self._retry_policy = retry_policy if retry_policy is not None else RetryPolicy()
        self._sleep = sleep
        self._owns_http_client = http_client is None
        self._http = (
            http_client
            if http_client is not None
            else httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds))
        )

    async def aclose(self) -> None:
        """Release the HTTP connection pool if this client created it."""
        if self._owns_http_client:
            await self._http.aclose()

    # --- system -------------------------------------------------------------

    async def get_system_status(self, trace: TraceContext) -> ApiResponse[SystemStatus]:
        """Read the API's health, reference time and data window."""
        return await self._call(SystemStatus, "GET", "/health", trace)

    # --- assets -------------------------------------------------------------

    async def search_assets(
        self, request: AssetSearchRequest, trace: TraceContext
    ) -> ApiResponse[AssetSearchResult]:
        """Search assets by name, tag or type."""
        return await self._call(
            AssetSearchResult, "GET", "/assets/search", trace, params=_query_params(request)
        )

    async def get_asset_metadata(
        self, asset_id: str, trace: TraceContext
    ) -> ApiResponse[AssetMetadata]:
        """Read the engineering data of one asset."""
        return await self._call(
            AssetMetadata, "GET", f"/assets/{_path_segment(asset_id)}/metadata", trace
        )

    # --- alarms -------------------------------------------------------------

    async def get_alarms(
        self, request: AlarmListRequest, trace: TraceContext
    ) -> ApiResponse[AlarmPage]:
        """Read one page of alarms."""
        return await self._call(AlarmPage, "GET", "/alarms", trace, params=_query_params(request))

    async def get_all_alarms(
        self, request: AlarmListRequest, trace: TraceContext, *, max_items: int
    ) -> ApiResponse[AlarmCollection]:
        """Follow pagination until every matching alarm is read or the cap is hit.

        Args:
            request: Filters and sort order. Its ``page`` is ignored; reading
                always starts at the first page.
            trace: Trace context for every page request.
            max_items: Hard cap on the number of alarms returned, which bounds
                both memory use and the number of requests.
        """
        if max_items < 1:
            raise ValueError("max_items must be at least 1")
        page_size = min(request.page_size, max_items, MAX_PAGE_SIZE)
        alarms: list[Alarm] = []
        total_items = 0
        pages_fetched = 0
        retries = 0
        last: ApiResponse[AlarmPage] | None = None
        has_next = True
        while has_next and len(alarms) < max_items:
            page_request = request.model_copy(
                update={"page": pages_fetched + 1, "page_size": page_size}
            )
            last = await self.get_alarms(page_request, trace)
            pages_fetched += 1
            retries += last.attempts - 1
            total_items = last.data.pagination.total_items
            alarms.extend(last.data.data[: max_items - len(alarms)])
            # An empty page ends the reading even if the API claims there is
            # another one; otherwise a wrong flag would be followed forever.
            has_next = last.data.pagination.has_next and bool(last.data.data)
        collection = AlarmCollection(
            alarms=alarms,
            total_items=total_items,
            pages_fetched=pages_fetched,
            truncated=total_items > len(alarms),
        )
        return ApiResponse(
            data=collection,
            status_code=last.status_code if last is not None else 200,
            attempts=1 + retries,
            trace_id=last.trace_id if last is not None else trace.trace_id,
        )

    async def get_alarm(self, alarm_id: str, trace: TraceContext) -> ApiResponse[AlarmDetails]:
        """Read one alarm."""
        return await self._call(AlarmDetails, "GET", f"/alarms/{_path_segment(alarm_id)}", trace)

    async def summarize_alarms(
        self, request: AlarmSummaryRequest, trace: TraceContext
    ) -> ApiResponse[AlarmSummary]:
        """Aggregate alarms into groups with KPIs."""
        return await self._call(AlarmSummary, "POST", "/alarms/summary", trace, body=request)

    async def get_alarm_trends(
        self, request: AlarmTrendsRequest, trace: TraceContext
    ) -> ApiResponse[AlarmTrends]:
        """Compute bucketed alarm metrics over time."""
        return await self._call(AlarmTrends, "POST", "/alarms/trends", trace, body=request)

    async def correlate_alarms(
        self, request: AlarmCorrelationRequest, trace: TraceContext
    ) -> ApiResponse[AlarmCorrelation]:
        """Find alarms that tend to follow one another."""
        return await self._call(
            AlarmCorrelation, "POST", "/alarms/correlation", trace, body=request
        )

    async def analyze_flood(
        self, request: FloodAnalysisRequest, trace: TraceContext
    ) -> ApiResponse[FloodAnalysis]:
        """Detect alarm floods."""
        return await self._call(
            FloodAnalysis, "POST", "/alarms/flood-analysis", trace, body=request
        )

    async def get_rationalization_candidates(
        self, request: RationalizationRequest, trace: TraceContext
    ) -> ApiResponse[RationalizationCandidates]:
        """List alarms that should be reviewed."""
        return await self._call(
            RationalizationCandidates,
            "POST",
            "/alarms/rationalization-candidates",
            trace,
            body=request,
        )

    async def score_priority(
        self, alarm_id: str, trace: TraceContext
    ) -> ApiResponse[PriorityScore]:
        """Compute the priority score of one alarm."""
        return await self._call(
            PriorityScore, "POST", "/alarms/priority-score", trace, body={"alarm_id": alarm_id}
        )

    # --- recommendations ----------------------------------------------------

    async def get_operator_recommendations(
        self, request: OperatorRecommendationsRequest, trace: TraceContext
    ) -> ApiResponse[OperatorRecommendations]:
        """Ask for recommended operator actions for one alarm."""
        return await self._call(
            OperatorRecommendations,
            "POST",
            "/recommendations/operator-actions",
            trace,
            body=request,
        )

    # --- calculations and KPIs ----------------------------------------------

    async def generate_calculation(
        self, request: GenerateCalculationRequest, trace: TraceContext
    ) -> ApiResponse[GeneratedCalculation]:
        """Register a KPI calculation and receive its identifier."""
        return await self._call(
            GeneratedCalculation, "POST", "/calculation-code/generate", trace, body=request
        )

    async def execute_calculation(
        self, request: ExecuteCalculationRequest, trace: TraceContext
    ) -> ApiResponse[CalculationResult]:
        """Run a registered KPI calculation."""
        return await self._call(
            CalculationResult, "POST", "/calculation-code/execute", trace, body=request
        )

    async def get_kpi_definitions(self, trace: TraceContext) -> ApiResponse[KpiDefinitions]:
        """Read the KPI catalogue."""
        return await self._call(KpiDefinitions, "GET", "/analytics/kpi-definitions", trace)

    # --- transport ----------------------------------------------------------

    async def _call[ModelT: BaseModel](
        self,
        model: type[ModelT],
        method: str,
        path: str,
        trace: TraceContext,
        *,
        params: Mapping[str, str] | None = None,
        body: BaseModel | Mapping[str, Any] | None = None,
    ) -> ApiResponse[ModelT]:
        payload = _json_body(body)
        headers = self._headers(trace)
        retryer = Retryer(
            self._retry_policy,
            _is_retryable,
            on_retry=lambda attempt, error, delay: logger.warning(
                "alarm_api_retry",
                method=method,
                path=path,
                attempt=attempt,
                delay_seconds=round(delay, 3),
                reason=type(error).__name__,
            ),
            sleep=self._sleep,
        )

        async def attempt() -> _RawResponse:
            return await self._send(method, path, headers, params, payload)

        try:
            raw = await retryer.run(attempt)
        except AlarmApiError as error:
            error.attempts = retryer.attempts
            raise

        try:
            data = model.model_validate(raw.body)
        except ValidationError as error:
            logger.error(
                "alarm_api_contract_violation", method=method, path=path, reason=str(error)
            )
            failure = AlarmApiProtocolError(
                "The Alarm API returned a response that does not match its contract.",
                status_code=raw.status_code,
            )
            failure.attempts = retryer.attempts
            raise failure from error

        meta = raw.body.get("meta")
        echoed = meta.get("trace_id") if isinstance(meta, dict) else None
        return ApiResponse(
            data=data,
            status_code=raw.status_code,
            attempts=retryer.attempts,
            trace_id=echoed if isinstance(echoed, str) else None,
        )

    async def _send(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str],
        params: Mapping[str, str] | None,
        payload: dict[str, Any] | None,
    ) -> _RawResponse:
        started = time.perf_counter()
        try:
            response = await self._http.request(
                method,
                f"{self._base_url}{path}",
                headers=dict(headers),
                params=dict(params) if params else None,
                json=payload,
            )
        except httpx.TimeoutException as error:
            raise AlarmApiTimeoutError("The Alarm API did not answer in time.") from error
        except httpx.TransportError as error:
            raise AlarmApiConnectionError("The Alarm API could not be reached.") from error

        logger.info(
            "alarm_api_request",
            method=method,
            path=path,
            api_status_code=response.status_code,
            duration_ms=elapsed_ms(started),
        )
        if response.status_code >= _FIRST_ERROR_STATUS:
            raise _error_for(response)
        try:
            body = response.json()
        except ValueError as error:
            raise AlarmApiProtocolError(
                "The Alarm API returned a response that is not JSON.",
                status_code=response.status_code,
            ) from error
        if not isinstance(body, dict):
            raise AlarmApiProtocolError(
                "The Alarm API returned JSON that is not an object.",
                status_code=response.status_code,
            )
        return _RawResponse(body=body, status_code=response.status_code)

    def _headers(self, trace: TraceContext) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            TRACE_ID_HEADER: trace.trace_id,
            CLIENT_ID_HEADER: trace.client_id or self._client_id,
        }
        if trace.metadata_tag:
            headers[METADATA_TAG_HEADER] = trace.metadata_tag
        return headers


def _is_retryable(error: Exception) -> bool:
    return isinstance(error, AlarmApiError) and error.retryable


def _path_segment(identifier: str) -> str:
    """Encode an identifier for use as one URL path segment.

    Encoding every reserved character, including the slash, means an
    identifier can never address a different resource than intended. The dot
    segments are refused outright: they are not reserved characters, so they
    pass through encoding unchanged, and an HTTP client or server resolves
    them against the path.

    Raises:
        AlarmApiValidationError: If the identifier is empty or a dot segment.
    """
    if identifier.strip() in _UNADDRESSABLE_SEGMENTS:
        raise AlarmApiValidationError(f"{identifier!r} is not a valid identifier.")
    return quote(identifier, safe="")


def _query_params(request: BaseModel) -> dict[str, str]:
    """Convert a request model to query parameters.

    Unset fields are omitted, lists become comma-separated values, and
    timestamps are written as ISO 8601 UTC.
    """
    params: dict[str, str] = {}
    for name in type(request).model_fields:
        value = getattr(request, name)
        if value is None:
            continue
        if isinstance(value, list):
            if value:
                params[name] = ",".join(str(item) for item in value)
        elif isinstance(value, datetime):
            params[name] = to_iso(value)
        else:
            params[name] = str(value)
    return params


def _json_body(body: BaseModel | Mapping[str, Any] | None) -> dict[str, Any] | None:
    if body is None:
        return None
    if isinstance(body, BaseModel):
        dumped: dict[str, Any] = body.model_dump(mode="json", exclude_none=True)
        return dumped
    return dict(body)


def _error_for(response: httpx.Response) -> AlarmApiError:
    """Translate an HTTP error response into the matching exception."""
    status = response.status_code
    message, details = _error_content(response)
    if status in _AUTHENTICATION_STATUSES:
        return AlarmApiAuthenticationError(
            "The Alarm API rejected the configured credentials.", status_code=status
        )
    if status == _NOT_FOUND:
        return AlarmApiNotFoundError(message or "Not found.", status_code=status)
    if status in _VALIDATION_STATUSES:
        return AlarmApiValidationError(
            message or "The Alarm API rejected the request.", status_code=status, details=details
        )
    if status == _RATE_LIMITED:
        return AlarmApiRateLimitError(
            "The Alarm API is rate limiting requests.", status_code=status
        )
    if status in _UNAVAILABLE_STATUSES:
        return AlarmApiUnavailableError(
            "The Alarm API is temporarily unavailable.", status_code=status
        )
    return AlarmApiServerError(f"The Alarm API failed with status {status}.", status_code=status)


def _error_content(response: httpx.Response) -> tuple[str | None, list[dict[str, Any]] | None]:
    """Extract the message and field details from the API's error body.

    Only the documented ``error.message`` and ``error.details`` are read, and
    the message is truncated, so an unexpected body can never flood a log or
    leak through to a user.
    """
    try:
        body = response.json()
    except ValueError:
        return None, None
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return None, None
    message = error.get("message")
    details = error.get("details")
    return (
        message[:_MAX_ERROR_MESSAGE_LENGTH] if isinstance(message, str) else None,
        [item for item in details if isinstance(item, dict)] if isinstance(details, list) else None,
    )
