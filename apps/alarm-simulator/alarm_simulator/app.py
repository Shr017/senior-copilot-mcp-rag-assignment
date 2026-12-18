"""Application factory: wires routes, authentication, error handling and middleware.

``create_app`` builds everything the service needs, the dataset included, and
attaches it to the application object. Two applications built in one process,
as tests do, share nothing.
"""

import asyncio
from collections.abc import Sequence
from http import HTTPStatus
from typing import Any, Final

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse

from alarm_simulator import SERVICE_NAME, SERVICE_VERSION
from alarm_simulator.calculation_store import CalculationStore
from alarm_simulator.context import RequestContextMiddleware, error_response
from alarm_simulator.dataset import build_dataset
from alarm_simulator.dependencies import Services, require_token
from alarm_simulator.errors import ApiError, ErrorCode, code_for_status
from alarm_simulator.faults import FaultInjectionMiddleware, FaultRegistry, Sleep
from alarm_simulator.repository import AlarmRepository
from alarm_simulator.routes import admin, alarms, analytics, assets, calculations, health
from alarm_simulator.routes import recommendations as recommendation_routes
from alarm_simulator.settings import Settings
from opskit.logging import get_logger
from opskit.timeutil import to_iso, utc_now

MALFORMED_JSON_ERROR_TYPE: Final = "json_invalid"
API_DESCRIPTION: Final = (
    "Simulated alarm management system. Serves a deterministic alarm history with "
    "search, analytics and operator recommendations."
)

logger = get_logger(__name__)


def _validation_details(errors: Sequence[Any]) -> list[dict[str, Any]]:
    """Reduce pydantic's error list to the fields a client needs.

    The rejected input is left out on purpose: it can be large, and echoing
    it back would reflect whatever the client sent.
    """
    return [
        {
            "field": ".".join(str(part) for part in error["loc"]),
            "message": error["msg"],
            "type": error["type"],
        }
        for error in errors
    ]


async def _handle_api_error(request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, ApiError):
        raise error
    return error_response(
        request, error.status_code, error.code, error.message, error.details, error.headers
    )


async def _handle_validation_error(request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, RequestValidationError):
        raise error
    details = _validation_details(error.errors())
    if any(detail["type"] == MALFORMED_JSON_ERROR_TYPE for detail in details):
        return error_response(
            request,
            HTTPStatus.BAD_REQUEST,
            ErrorCode.BAD_REQUEST,
            "The request body is not valid JSON.",
            details,
        )
    return error_response(
        request,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.VALIDATION_ERROR,
        "The request failed validation.",
        details,
    )


async def _handle_http_exception(request: Request, error: Exception) -> JSONResponse:
    """Give framework errors, such as an unknown path, the uniform error shape."""
    if not isinstance(error, StarletteHTTPException):
        raise error
    return error_response(
        request,
        error.status_code,
        code_for_status(error.status_code),
        str(error.detail),
        headers=error.headers,
    )


def create_app(settings: Settings, *, sleep: Sleep = asyncio.sleep) -> FastAPI:
    """Build the simulator application.

    Args:
        settings: Configuration of this instance.
        sleep: How injected delays wait. Tests pass a stand-in so that a
            simulated delay takes no real time.
    """
    reference_time = settings.resolve_reference_time(utc_now())
    dataset = build_dataset(settings.seed, reference_time)
    services = Services(
        settings=settings,
        repository=AlarmRepository(dataset),
        calculations=CalculationStore(),
        faults=FaultRegistry(),
    )
    app = FastAPI(title=SERVICE_NAME, version=SERVICE_VERSION, description=API_DESCRIPTION)
    app.state.services = services

    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)

    authenticated = [Depends(require_token)]
    app.include_router(health.router)
    for module in (assets, alarms, analytics, recommendation_routes, calculations):
        app.include_router(module.router, dependencies=authenticated)
    if settings.enable_faults:
        app.include_router(admin.router, dependencies=authenticated)
        app.add_middleware(FaultInjectionMiddleware, registry=services.faults, sleep=sleep)
    # Added last so that it is outermost and sees every response.
    app.add_middleware(RequestContextMiddleware)

    logger.info(
        "simulator_ready",
        reference_time=to_iso(dataset.reference_time),
        seed=dataset.seed,
        assets=len(dataset.assets),
        alarms=len(dataset.alarms),
        fault_injection=settings.enable_faults,
    )
    return app
