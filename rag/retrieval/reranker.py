"""Metadata reranker: adjust the fused ranking with what is known about documents.

Rank fusion orders chunks by how well their text matches the query. Three
facts about the documents refine that order: whether the document names the
asset in question, whether it covers the asset's class, and whether it is a
superseded revision. The reranker also limits how many chunks one section of
one document may contribute, so that the result covers more than one source.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final

from rag.models import Chunk, DocumentStatus, RetrievalContext

# Fused scores of neighbouring ranks differ by one or two percent, so boosts
# of this size move a chunk a few places without overriding text relevance.
DEFAULT_ASSET_TAG_BOOST: Final = 0.10
DEFAULT_ASSET_CLASS_BOOST: Final = 0.05
# A superseded revision usually matches as well as its successor. The penalty
# places it below the current revision in that case, yet is small enough that
# a superseded passage which matches well is still returned. The caller can
# then tell the user that an older revision says something different.
DEFAULT_SUPERSEDED_PENALTY: Final = 0.05
DEFAULT_MAX_PER_SECTION: Final = 2


@dataclass(frozen=True, slots=True)
class Candidate:
    """A chunk under consideration for a query, with the scores gathered so far.

    ``dense_score`` or ``lexical_score`` is None when that search did not
    return the chunk. ``rerank_score`` is the score the final order is based
    on. ``lexical_coverage`` is the share of the query terms the chunk contains.
    """

    chunk: Chunk
    dense_score: float | None
    lexical_score: float | None
    fused_score: float
    rerank_score: float
    lexical_coverage: float = 0.0


class MetadataReranker:
    """Reorder candidates by document metadata and cap chunks per section.

    The boosts and the penalty are fractions of the fused score: a tag boost
    of 0.10 multiplies the score by 1.10, a penalty of 0.05 by 0.95.
    """

    def __init__(
        self,
        *,
        asset_tag_boost: float = DEFAULT_ASSET_TAG_BOOST,
        asset_class_boost: float = DEFAULT_ASSET_CLASS_BOOST,
        superseded_penalty: float = DEFAULT_SUPERSEDED_PENALTY,
        max_per_section: int = DEFAULT_MAX_PER_SECTION,
    ) -> None:
        if asset_tag_boost < 0 or asset_class_boost < 0:
            raise ValueError("boosts must not be negative")
        if not 0 <= superseded_penalty <= 1:
            raise ValueError("superseded_penalty must be between 0 and 1")
        if max_per_section < 1:
            raise ValueError("max_per_section must be at least 1")
        self._asset_tag_boost = asset_tag_boost
        self._asset_class_boost = asset_class_boost
        self._superseded_penalty = superseded_penalty
        self._max_per_section = max_per_section

    def rerank(self, candidates: Sequence[Candidate], context: RetrievalContext) -> list[Candidate]:
        """Return the candidates best first, with ``rerank_score`` set.

        Candidates beyond the per-section limit are dropped. Equal scores are
        ordered by chunk identifier so that the result is deterministic.
        """
        scored = [
            replace(
                candidate, rerank_score=candidate.fused_score * self._factor(candidate, context)
            )
            for candidate in candidates
        ]
        scored.sort(key=lambda candidate: (-candidate.rerank_score, candidate.chunk.chunk_id))

        kept: list[Candidate] = []
        per_section: Counter[tuple[str, tuple[str, ...]]] = Counter()
        for candidate in scored:
            section = (candidate.chunk.source_file, tuple(candidate.chunk.section_path))
            if per_section[section] < self._max_per_section:
                per_section[section] += 1
                kept.append(candidate)
        return kept

    def _factor(self, candidate: Candidate, context: RetrievalContext) -> float:
        metadata = candidate.chunk.metadata
        factor = 1.0
        if set(context.asset_tags).intersection(metadata.applies_to):
            factor += self._asset_tag_boost
        if set(context.asset_classes).intersection(metadata.asset_classes):
            factor += self._asset_class_boost
        if metadata.status is DocumentStatus.SUPERSEDED:
            factor *= 1.0 - self._superseded_penalty
        return factor
