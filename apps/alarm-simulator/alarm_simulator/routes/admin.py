"""Fault injection routes; mounted only when fault injection is enabled."""

from fastapi import APIRouter

from alarm_simulator.dependencies import FaultRegistryDep, MetaDep
from alarm_simulator.errors import BadRequestError
from alarm_simulator.faults import FaultLimitError
from alarm_simulator.routes.support import build_response
from alarm_simulator.schemas.service import (
    FaultListResponse,
    FaultRequest,
    FaultResponse,
    FaultsClearedResponse,
)

router = APIRouter(prefix="/admin/faults", tags=["fault injection"])


@router.post("", summary="Inject a fault on a path prefix")
def add_fault(body: FaultRequest, registry: FaultRegistryDep, meta: MetaDep) -> FaultResponse:
    """Make requests under ``path_prefix`` fail, slow down or time out."""
    try:
        fault = registry.add(
            body.path_prefix, body.mode, body.status_code, body.delay_ms, body.remaining
        )
    except FaultLimitError as error:
        raise BadRequestError(str(error)) from error
    return build_response(FaultResponse, fault, meta)


@router.get("", summary="List the injected faults")
def list_faults(registry: FaultRegistryDep, meta: MetaDep) -> FaultListResponse:
    """Return the faults currently in force, oldest first."""
    return build_response(FaultListResponse, None, meta, faults=registry.list())


@router.delete("", summary="Remove every injected fault")
def clear_faults(registry: FaultRegistryDep, meta: MetaDep) -> FaultsClearedResponse:
    """Remove all faults and report how many there were."""
    return FaultsClearedResponse(removed=registry.clear(), meta=meta)
