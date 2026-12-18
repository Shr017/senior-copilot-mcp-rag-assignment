"""Reciprocal rank fusion of several rankings into one.

Dense similarity and BM25 scores are on different scales and cannot be added.
Rank fusion uses only the position of each item in each ranking, which makes
it independent of the scales (Cormack, Clarke and Buettcher, SIGIR 2009).
"""

from collections.abc import Sequence
from typing import Final

RRF_K: Final = 60


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]], *, k: int = RRF_K
) -> dict[str, float]:
    """Fuse rankings of item identifiers into one scored ranking.

    Each ranking lists identifiers best first. An item scores ``1 / (k + rank)``
    for every ranking it appears in, with ranks starting at 1. The constant
    ``k`` damps the advantage of the very top ranks; 60 is the value from the
    original paper.

    Returns:
        Identifier to fused score, ordered best first. Ties are ordered by
        identifier so that the result is deterministic.

    Raises:
        ValueError: If ``k`` is not positive.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, identifier in enumerate(ranking, start=1):
            scores[identifier] = scores.get(identifier, 0.0) + 1.0 / (k + rank)
    return dict(sorted(scores.items(), key=lambda item: (-item[1], item[0])))
