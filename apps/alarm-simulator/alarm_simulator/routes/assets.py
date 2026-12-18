"""Asset routes: search and engineering metadata."""

from dataclasses import asdict
from typing import Annotated, Final

from fastapi import APIRouter, Query

from alarm_simulator.dependencies import MetaDep, RepositoryDep, asset_or_404
from alarm_simulator.routes.support import build_response
from alarm_simulator.schemas.assets import AssetMetadataResponse, AssetSearchResponse, AssetSummary
from alarm_simulator.schemas.common import Identifier

DEFAULT_SEARCH_LIMIT: Final = 10
MAX_SEARCH_LIMIT: Final = 100
MAX_QUERY_LENGTH: Final = 100

router = APIRouter(prefix="/assets", tags=["assets"])


@router.get("/search", summary="Search assets by name, tag or type")
def search_assets(
    repository: RepositoryDep,
    meta: MetaDep,
    query: Annotated[
        str,
        Query(
            min_length=1,
            max_length=MAX_QUERY_LENGTH,
            pattern=r"\S",
            description="Words that must all occur in the asset name, tag or type.",
        ),
    ],
    site: Annotated[Identifier | None, Query(description="Restrict to one site.")] = None,
    unit: Annotated[Identifier | None, Query(description="Restrict to one unit.")] = None,
    asset_type: Annotated[
        Identifier | None, Query(description="Restrict to one asset type.")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_SEARCH_LIMIT)] = DEFAULT_SEARCH_LIMIT,
) -> AssetSearchResponse:
    """Return the assets that match every word of the query, best match first."""
    found = repository.search_assets(
        query, site=site, unit=unit, asset_type=asset_type, limit=limit
    )
    results = [
        AssetSummary.model_validate({**asdict(match.asset), "match_score": match.match_score})
        for match in found.matches
    ]
    return AssetSearchResponse(
        query=query, results=results, total=found.total, limit=limit, meta=meta
    )


@router.get("/{asset_id}/metadata", summary="Engineering metadata of one asset")
def asset_metadata(
    asset_id: str, repository: RepositoryDep, meta: MetaDep
) -> AssetMetadataResponse:
    """Return design limits, alarm setpoints and related assets of an asset."""
    return build_response(AssetMetadataResponse, asset_or_404(repository, asset_id), meta)
