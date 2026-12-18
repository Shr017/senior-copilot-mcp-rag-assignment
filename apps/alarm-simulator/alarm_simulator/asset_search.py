"""Free-text search over the asset catalogue.

An asset matches when every word of the query occurs in its name, its tag or
its type, ignoring case. The score says how well: a query word that is a whole
word of the name, or the whole tag, counts for more than a partial match, and
a match on the type alone counts least.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from alarm_simulator.domain import Asset

WHOLE_WORD_SCORE: Final = 1.0
PARTIAL_SCORE: Final = 0.75
TYPE_ONLY_SCORE: Final = 0.5
_SCORE_DECIMALS: Final = 3


@dataclass(frozen=True, slots=True)
class AssetMatch:
    """An asset that matched a query and how well it matched."""

    asset: Asset
    match_score: float


@dataclass(frozen=True, slots=True)
class AssetSearchResult:
    """The best matches for a query and the number of assets that matched."""

    matches: tuple[AssetMatch, ...]
    total: int


def _token_score(token: str, asset: Asset) -> float | None:
    """Score one query word against one asset, or ``None`` if it is absent."""
    name = asset.asset_name.lower()
    tag = asset.tag.lower()
    if token in name.split() or token == tag:
        return WHOLE_WORD_SCORE
    if token in name or token in tag:
        return PARTIAL_SCORE
    if token in asset.asset_type.lower().replace("_", " "):
        return TYPE_ONLY_SCORE
    return None


def match_score(query: str, asset: Asset) -> float | None:
    """Return how well ``asset`` matches ``query``, or ``None`` if it does not.

    The score is the mean of the per-word scores and lies between 0 and 1.
    """
    scores: list[float] = []
    for token in query.lower().split():
        score = _token_score(token, asset)
        if score is None:
            return None
        scores.append(score)
    if not scores:
        return None
    return round(sum(scores) / len(scores), _SCORE_DECIMALS)


def _same(text: str, other: str | None) -> bool:
    return other is None or text.casefold() == other.casefold()


def search_assets(
    assets: Sequence[Asset],
    query: str,
    *,
    site: str | None = None,
    unit: str | None = None,
    asset_type: str | None = None,
    limit: int,
) -> AssetSearchResult:
    """Search ``assets`` for ``query`` within the optional site, unit and type.

    Results are ordered with an exact name match first, then by descending
    score, then by asset identifier.
    """
    wanted_name = " ".join(query.lower().split())
    matches: list[AssetMatch] = []
    for asset in assets:
        in_scope = (
            _same(asset.site, site)
            and _same(asset.unit, unit)
            and _same(asset.asset_type, asset_type)
        )
        score = match_score(query, asset) if in_scope else None
        if score is not None:
            matches.append(AssetMatch(asset, score))
    matches.sort(
        key=lambda match: (
            match.asset.asset_name.lower() != wanted_name,
            -match.match_score,
            match.asset.asset_id,
        )
    )
    return AssetSearchResult(matches=tuple(matches[:limit]), total=len(matches))
