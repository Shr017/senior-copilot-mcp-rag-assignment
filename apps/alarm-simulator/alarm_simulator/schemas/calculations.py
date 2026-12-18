"""Schemas of the calculation endpoints and the KPI catalogue."""

from typing import Literal, Self

from pydantic import Field, model_validator

from alarm_simulator.analytics.calculations import CalculationType
from alarm_simulator.schemas.common import (
    MAX_SCOPE_ASSETS,
    Identifier,
    Meta,
    RequestModel,
    ResponseModel,
    UtcDateTime,
)


class CalculationFilters(RequestModel):
    """The alarms a calculation runs over."""

    site: Identifier | None = None
    unit: Identifier | None = None
    asset_ids: list[Identifier] | None = Field(
        default=None, min_length=1, max_length=MAX_SCOPE_ASSETS
    )
    start_time: UtcDateTime
    end_time: UtcDateTime

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be before end_time")
        return self


class GenerateCalculationRequest(RequestModel):
    """Body of ``POST /calculation-code/generate``."""

    calculation_type: CalculationType
    filters: CalculationFilters


class ExecuteCalculationRequest(RequestModel):
    """Body of ``POST /calculation-code/execute``.

    ``filters`` replaces the filters stored when the calculation was
    generated; without it the stored filters are used.
    """

    calculation_id: Identifier
    filters: CalculationFilters | None = None


class CalculationFiltersModel(ResponseModel):
    """The alarm selection a calculation runs over."""

    site: str | None
    unit: str | None
    asset_ids: list[str] | None
    start_time: UtcDateTime
    end_time: UtcDateTime


class GenerateCalculationResponse(ResponseModel):
    """Body of ``POST /calculation-code/generate``.

    ``code`` is illustrative text. The service runs its own implementation of
    the calculation and never executes this or any submitted code.
    """

    calculation_id: str
    calculation_type: CalculationType
    language: Literal["python"]
    code: str
    description: str
    output_unit: str
    filters: CalculationFiltersModel
    created_at: UtcDateTime
    meta: Meta


class BreakdownItemModel(ResponseModel):
    """One labelled component of a calculation result."""

    key: str
    value: float


class CalculationResultModel(ResponseModel):
    """The outcome of a calculation; nulls mark what is undefined."""

    value: float | None
    unit: str
    interpretation: str
    target: float | None
    meets_target: bool | None
    breakdown: list[BreakdownItemModel]


class ExecuteCalculationResponse(ResponseModel):
    """Body of ``POST /calculation-code/execute``."""

    calculation_id: str
    calculation_type: CalculationType
    status: Literal["completed"]
    result: CalculationResultModel
    inputs_used: dict[str, int | float]
    filters: CalculationFiltersModel
    meta: Meta


class KpiDefinitionModel(ResponseModel):
    """What one KPI measures and how it is computed."""

    name: str
    display_name: str
    description: str
    formula: str
    unit: str
    target: str | None
    source: str


class KpiDefinitionsResponse(ResponseModel):
    """Body of ``GET /analytics/kpi-definitions``."""

    kpis: list[KpiDefinitionModel]
    meta: Meta
