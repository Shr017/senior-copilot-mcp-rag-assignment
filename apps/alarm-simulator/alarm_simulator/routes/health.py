"""The liveness route, the only one that needs no token."""

from fastapi import APIRouter

from alarm_simulator import SERVICE_NAME, SERVICE_VERSION
from alarm_simulator.dependencies import MetaDep, RepositoryDep
from alarm_simulator.schemas.common import TimeRangeEcho
from alarm_simulator.schemas.service import DatasetCounts, HealthResponse

router = APIRouter(tags=["service"])


@router.get("/health", summary="Liveness and dataset description")
def health(repository: RepositoryDep, meta: MetaDep) -> HealthResponse:
    """Report that the service is up and which dataset it serves."""
    dataset = repository.dataset
    return HealthResponse(
        status="ok",
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        reference_time=dataset.reference_time,
        data_window=TimeRangeEcho(start_time=dataset.window_start, end_time=dataset.reference_time),
        counts=DatasetCounts(assets=len(dataset.assets), alarms=len(dataset.alarms)),
        meta=meta,
    )
