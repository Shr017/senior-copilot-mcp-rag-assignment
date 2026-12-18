"""Schemas of the asset endpoints."""

from datetime import date

from alarm_simulator.domain import Criticality, Direction, Severity
from alarm_simulator.schemas.common import Meta, ResponseModel


class AssetSummary(ResponseModel):
    """An asset as it appears in search results."""

    asset_id: str
    asset_name: str
    tag: str
    asset_type: str
    site: str
    unit: str
    area: str
    criticality: Criticality
    match_score: float


class AssetSearchResponse(ResponseModel):
    """Body of ``GET /assets/search``."""

    query: str
    results: list[AssetSummary]
    total: int
    limit: int
    meta: Meta


class DesignLimitModel(ResponseModel):
    """An operating or protective limit; either bound may be null."""

    parameter: str
    unit: str
    low: float | None
    high: float | None


class AlarmSetpointModel(ResponseModel):
    """A configured alarm; ``setpoint`` and ``unit`` are null for discrete alarms."""

    alarm_name: str
    parameter: str
    setpoint: float | None
    unit: str | None
    severity: Severity
    direction: Direction


class RelatedAssetModel(ResponseModel):
    """A neighbouring asset and how it relates to this one."""

    asset_id: str
    asset_name: str
    relationship: str


class AssetMetadataResponse(ResponseModel):
    """Body of ``GET /assets/{asset_id}/metadata``."""

    asset_id: str
    asset_name: str
    tag: str
    asset_type: str
    site: str
    unit: str
    area: str
    criticality: Criticality
    manufacturer: str
    model: str
    installed_on: date
    parent_system: str
    description: str
    design_limits: list[DesignLimitModel]
    alarm_setpoints: list[AlarmSetpointModel]
    related_assets: list[RelatedAssetModel]
    maintenance_strategy: str
    meta: Meta
