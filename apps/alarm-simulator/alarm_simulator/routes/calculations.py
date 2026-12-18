"""Calculation routes: register a built-in KPI calculation, then run it.

"Generate" records which built-in calculation to run and returns its formula
as text for the client to read. "Execute" runs the built-in function. No code
from a client, and none of the returned text, is ever executed.
"""

from fastapi import APIRouter

from alarm_simulator.analytics.calculations import CALCULATIONS, run_calculation
from alarm_simulator.calculation_store import CalculationScope, UnknownCalculationError
from alarm_simulator.dependencies import CalculationStoreDep, MetaDep, RepositoryDep
from alarm_simulator.errors import NotFoundError
from alarm_simulator.repository import AlarmFilter
from alarm_simulator.routes.support import analysis_time, build_response
from alarm_simulator.schemas.calculations import (
    CalculationFilters,
    ExecuteCalculationRequest,
    ExecuteCalculationResponse,
    GenerateCalculationRequest,
    GenerateCalculationResponse,
)
from opskit.timeutil import utc_now

router = APIRouter(prefix="/calculation-code", tags=["calculations"])


def _scope_of(filters: CalculationFilters) -> CalculationScope:
    return CalculationScope(
        site=filters.site,
        unit=filters.unit,
        asset_ids=None if filters.asset_ids is None else tuple(filters.asset_ids),
        start_time=filters.start_time,
        end_time=filters.end_time,
    )


@router.post("/generate", summary="Register a built-in KPI calculation")
def generate_calculation(
    body: GenerateCalculationRequest, store: CalculationStoreDep, meta: MetaDep
) -> GenerateCalculationResponse:
    """Record a calculation and return its identifier and illustrative formula."""
    calculation = store.create(body.calculation_type, _scope_of(body.filters), utc_now())
    spec = CALCULATIONS[calculation.calculation_type]
    return build_response(
        GenerateCalculationResponse,
        calculation,
        meta,
        language="python",
        code=spec.code,
        description=spec.description,
        output_unit=spec.output_unit,
    )


@router.post("/execute", summary="Run a registered calculation")
def execute_calculation(
    body: ExecuteCalculationRequest,
    store: CalculationStoreDep,
    repository: RepositoryDep,
    meta: MetaDep,
) -> ExecuteCalculationResponse:
    """Run the built-in function behind a registered calculation."""
    try:
        calculation = store.get(body.calculation_id)
    except UnknownCalculationError:
        raise NotFoundError(f"Calculation {body.calculation_id!r} was not found.") from None
    scope = calculation.filters if body.filters is None else _scope_of(body.filters)
    alarms = repository.find_alarms(
        AlarmFilter(
            asset_ids=None if scope.asset_ids is None else frozenset(scope.asset_ids),
            site=scope.site,
            unit=scope.unit,
            start_time=scope.start_time,
            end_time=scope.end_time,
        )
    )
    outcome = run_calculation(
        calculation.calculation_type,
        alarms,
        start=scope.start_time,
        end=scope.end_time,
        as_of=analysis_time(repository, scope.end_time),
    )
    return build_response(
        ExecuteCalculationResponse,
        None,
        meta,
        calculation_id=calculation.calculation_id,
        calculation_type=calculation.calculation_type,
        status="completed",
        result=outcome,
        inputs_used=outcome.inputs_used,
        filters=scope,
    )
