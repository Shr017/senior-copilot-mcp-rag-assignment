"""Retrieval service: answer a query with cited passages and a confidence level.

A search runs dense and lexical retrieval under the same metadata filters,
fuses the two rankings, reranks by document metadata and assesses how well the
corpus supports the query. Chunks flagged by the injection scanner are never
returned as evidence; they are reported separately as quarantined.
"""

import threading
import time
from collections.abc import Sequence
from typing import Final

from opskit.logging import get_logger
from rag.models import (
    Chunk,
    ConfidenceLevel,
    DocumentSummary,
    RetrievalContext,
    RetrievalFilters,
    RetrievalResult,
    RetrievedChunk,
)
from rag.retrieval.citation import format_citation
from rag.retrieval.confidence import ConfidenceAssessment, assess_confidence
from rag.retrieval.embedder import Embedder
from rag.retrieval.fusion import reciprocal_rank_fusion
from rag.retrieval.lexical import LexicalHit, LexicalIndex
from rag.retrieval.reranker import Candidate, MetadataReranker
from rag.retrieval.tokenizer import tokenize
from rag.retrieval.vector_store import ScoredChunk, VectorStore
from rag.settings import RagSettings

# Each search fetches more candidates than it returns, so that fusion and
# reranking have something to choose from.
CANDIDATES_PER_RESULT: Final = 4
MIN_CANDIDATES: Final = 20
MILLISECONDS_PER_SECOND: Final = 1000.0
SCORE_LOG_DIGITS: Final = 4

logger = get_logger(__name__)


class RetrievalService:
    """Hybrid search over the indexed documents.

    The service is synchronous and safe to call from several threads. The
    lexical index is built from the vector store on first use and rebuilt when
    the number of stored chunks changes; call ``refresh`` after an ingestion
    run to pick up changes that leave the count the same.
    """

    def __init__(
        self,
        embedder: Embedder,
        store: VectorStore,
        settings: RagSettings,
        reranker: MetadataReranker | None = None,
    ) -> None:
        self._embedder = embedder
        self._store = store
        self._default_top_k = settings.rag_top_k
        self._thresholds = settings.confidence_thresholds()
        self._reranker = MetadataReranker() if reranker is None else reranker
        self._lock = threading.Lock()
        self._lexical_index: LexicalIndex | None = None

    def search(
        self,
        query: str,
        filters: RetrievalFilters | None = None,
        context: RetrievalContext | None = None,
        top_k: int | None = None,
    ) -> RetrievalResult:
        """Return the passages that support ``query``.

        ``filters`` restricts the documents searched. ``context`` names the
        asset the query is about and only influences the order. ``top_k`` is
        the number of passages wanted and defaults to the configured value.

        When the confidence is ``none`` the result carries no passages, so a
        caller cannot mistake an unrelated passage for support.

        Raises:
            ValueError: If ``top_k`` is less than 1.
            EmbeddingError: If the query cannot be embedded.
            VectorStoreError: If the index cannot be searched.
        """
        started = time.perf_counter()
        limit = self._default_top_k if top_k is None else top_k
        if limit < 1:
            raise ValueError("top_k must be at least 1")
        active_filters = RetrievalFilters() if filters is None else filters
        ranked = self._ranked_candidates(
            query, active_filters, RetrievalContext() if context is None else context, limit
        )

        assessment = self._assess(ranked)
        chunks: list[RetrievedChunk] = []
        quarantined: list[RetrievedChunk] = []
        if assessment.level is not ConfidenceLevel.NONE:
            chunks, quarantined = _select(ranked, limit)

        result = RetrievalResult(
            query=query,
            filters=active_filters,
            confidence=assessment.level,
            confidence_reason=assessment.reason,
            chunks=chunks,
            quarantined=quarantined,
            candidates_considered=len(ranked),
            duration_ms=(time.perf_counter() - started) * MILLISECONDS_PER_SECOND,
        )
        logger.info(
            "retrieval_completed",
            retrieval_query=query,
            filters=active_filters.model_dump(mode="json", exclude_none=True),
            retrieved_doc_ids=[f"{chunk.doc_id} rev {chunk.revision}" for chunk in chunks],
            retrieval_scores=[round(chunk.rerank_score, SCORE_LOG_DIGITS) for chunk in chunks],
            quarantined_chunk_ids=[chunk.chunk_id for chunk in quarantined],
            confidence=assessment.level.value,
            candidates_considered=result.candidates_considered,
            duration_ms=round(result.duration_ms, 1),
        )
        return result

    def list_documents(self) -> list[DocumentSummary]:
        """Return one summary per indexed document revision, ordered by document number."""
        by_file: dict[str, list[Chunk]] = {}
        for chunk in self._store.all_chunks():
            by_file.setdefault(chunk.source_file, []).append(chunk)
        summaries = [
            DocumentSummary(
                source_file=source_file,
                content_hash=chunks[0].content_hash,
                chunk_count=len(chunks),
                quarantined_chunks=sum(1 for chunk in chunks if chunk.quarantined),
                **chunks[0].metadata.model_dump(),
            )
            for source_file, chunks in by_file.items()
        ]
        return sorted(
            summaries, key=lambda summary: (summary.doc_id, summary.revision, summary.source_file)
        )

    def refresh(self) -> None:
        """Rebuild the lexical index from the vector store."""
        with self._lock:
            self._lexical_index = self._build_lexical_index()

    def _ranked_candidates(
        self, query: str, filters: RetrievalFilters, context: RetrievalContext, limit: int
    ) -> list[Candidate]:
        """Run both searches under the same filters, fuse the rankings and rerank."""
        if not tokenize(query):
            return []
        pool = max(limit * CANDIDATES_PER_RESULT, MIN_CANDIDATES)
        dense = {
            hit.chunk.chunk_id: hit
            for hit in self._store.search(self._embedder.embed_query(query), pool, filters)
        }
        lexical = {
            hit.chunk.chunk_id: hit
            for hit in self._current_lexical_index().search(query, pool, filters)
        }
        fused = reciprocal_rank_fusion([list(dense), list(lexical)])
        candidates = [
            _to_candidate(fused_score, dense.get(chunk_id), lexical.get(chunk_id))
            for chunk_id, fused_score in fused.items()
        ]
        return self._reranker.rerank(candidates, context)

    def _assess(self, ranked: Sequence[Candidate]) -> ConfidenceAssessment:
        """Assess the support for the query from the chunks that may be returned.

        Quarantined chunks are left out: text that is withheld from the caller
        must not make the result look better supported than it is.
        """
        clean = [candidate for candidate in ranked if not candidate.chunk.quarantined]
        dense_scores = [
            candidate.dense_score for candidate in clean if candidate.dense_score is not None
        ]
        return assess_confidence(
            top_dense_score=max(dense_scores, default=None),
            lexical_coverage=max((candidate.lexical_coverage for candidate in clean), default=0.0),
            thresholds=self._thresholds,
        )

    def _current_lexical_index(self) -> LexicalIndex:
        with self._lock:
            index = self._lexical_index
            if index is None or len(index) != self._store.count():
                index = self._build_lexical_index()
                self._lexical_index = index
            return index

    def _build_lexical_index(self) -> LexicalIndex:
        chunks = sorted(self._store.all_chunks(), key=lambda chunk: chunk.chunk_id)
        logger.info("lexical_index_built", chunks=len(chunks))
        return LexicalIndex(chunks)


def _to_candidate(
    fused_score: float, dense_hit: ScoredChunk | None, lexical_hit: LexicalHit | None
) -> Candidate:
    if dense_hit is not None:
        chunk = dense_hit.chunk
    elif lexical_hit is not None:
        chunk = lexical_hit.chunk
    else:
        raise ValueError("a candidate needs a dense hit or a lexical hit")
    return Candidate(
        chunk=chunk,
        dense_score=None if dense_hit is None else dense_hit.score,
        lexical_score=None if lexical_hit is None else lexical_hit.score,
        fused_score=fused_score,
        rerank_score=fused_score,
        lexical_coverage=0.0 if lexical_hit is None else lexical_hit.coverage,
    )


def _select(
    ranked: Sequence[Candidate], limit: int
) -> tuple[list[RetrievedChunk], list[RetrievedChunk]]:
    """Take the best ``limit`` clean chunks, and the flagged chunks ranked among them.

    A flagged chunk is reported as quarantined only if it would have been
    returned, that is if it ranks above the last clean chunk taken. Ranks
    count from 1 within each list.
    """
    chunks: list[RetrievedChunk] = []
    quarantined: list[RetrievedChunk] = []
    for candidate in ranked:
        if len(chunks) == limit:
            break
        if candidate.chunk.quarantined:
            quarantined.append(_to_retrieved(candidate, len(quarantined) + 1))
        else:
            chunks.append(_to_retrieved(candidate, len(chunks) + 1))
    return chunks, quarantined


def _to_retrieved(candidate: Candidate, rank: int) -> RetrievedChunk:
    chunk = candidate.chunk
    metadata = chunk.metadata
    return RetrievedChunk(
        chunk_id=chunk.chunk_id,
        doc_id=metadata.doc_id,
        title=metadata.title,
        doc_type=metadata.doc_type,
        revision=metadata.revision,
        status=metadata.status,
        effective_date=metadata.effective_date,
        asset_classes=metadata.asset_classes,
        applies_to=metadata.applies_to,
        site=metadata.site,
        section_path=chunk.section_path,
        source_file=chunk.source_file,
        start_line=chunk.start_line,
        end_line=chunk.end_line,
        page=chunk.page,
        text=chunk.text,
        citation=format_citation(chunk),
        dense_score=candidate.dense_score,
        lexical_score=candidate.lexical_score,
        fused_score=candidate.fused_score,
        rerank_score=candidate.rerank_score,
        rank=rank,
        quarantined=chunk.quarantined,
        injection_findings=chunk.injection_findings,
    )
