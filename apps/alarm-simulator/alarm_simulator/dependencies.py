"""FastAPI dependencies: the shared services, authentication and response metadata.

The application object owns its services. Route handlers reach them through
the dependencies in this module and never through module-level state.
"""

import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from alarm_simulator.calculation_store import CalculationStore
from alarm_simulator.context import build_meta
from alarm_simulator.domain import Alarm, Asset
from alarm_simulator.errors import NotFoundError, UnauthorizedError
from alarm_simulator.faults import FaultRegistry
from alarm_simulator.repository import AlarmNotFoundError, AlarmRepository, AssetNotFoundError
from alarm_simulator.schemas.common import Meta
from alarm_simulator.settings import Settings


@dataclass(frozen=True, slots=True)
class Services:
    """Everything a request handler may need, created once per application."""

    settings: Settings
    repository: AlarmRepository
    calculations: CalculationStore
    faults: FaultRegistry


_bearer_scheme = HTTPBearer(
    auto_error=False, description="The API token configured as SIMULATOR_API_TOKEN."
)


def get_services(request: Request) -> Services:
    """Return the services of the application serving ``request``."""
    services = request.app.state.services
    if not isinstance(services, Services):
        raise TypeError("the application was not built by create_app")
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


def require_token(
    services: ServicesDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> None:
    """Reject the request unless it carries the configured bearer token.

    The comparison takes the same time whether or not the token is right, so
    response timing does not reveal how much of a guess was correct.

    Raises:
        UnauthorizedError: If the token is missing or wrong.
    """
    expected = services.settings.api_token.get_secret_value().encode()
    presented = credentials.credentials.encode() if credentials is not None else b""
    if credentials is None or not hmac.compare_digest(presented, expected):
        raise UnauthorizedError("A valid bearer token is required.")


def get_repository(services: ServicesDep) -> AlarmRepository:
    """Return the alarm repository."""
    return services.repository


def get_calculation_store(services: ServicesDep) -> CalculationStore:
    """Return the store of generated calculations."""
    return services.calculations


def get_fault_registry(services: ServicesDep) -> FaultRegistry:
    """Return the fault injection registry."""
    return services.faults


RepositoryDep = Annotated[AlarmRepository, Depends(get_repository)]
CalculationStoreDep = Annotated[CalculationStore, Depends(get_calculation_store)]
FaultRegistryDep = Annotated[FaultRegistry, Depends(get_fault_registry)]
MetaDep = Annotated[Meta, Depends(build_meta)]


def alarm_or_404(repository: AlarmRepository, alarm_id: str) -> Alarm:
    """Return the alarm, translating a failed lookup into a 404 error."""
    try:
        return repository.get_alarm(alarm_id)
    except AlarmNotFoundError:
        raise NotFoundError(f"Alarm {alarm_id!r} was not found.") from None


def asset_or_404(repository: AlarmRepository, asset_id: str) -> Asset:
    """Return the asset, translating a failed lookup into a 404 error."""
    try:
        return repository.get_asset(asset_id)
    except AssetNotFoundError:
        raise NotFoundError(f"Asset {asset_id!r} was not found.") from None
