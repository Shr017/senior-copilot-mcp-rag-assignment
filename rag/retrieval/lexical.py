"""Lexical search over the chunks of the index.

Dense search finds passages that mean the same as the query. Lexical search
finds passages that contain the query's exact terms, which matters for asset
tags, document numbers and setpoints. The index is built in memory from the
chunks stored in the vector store.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from rag.models import Chunk, RetrievalFilters
from rag.retrieval.bm25 import Bm25Index
from rag.retrieval.tokenizer import tokenize


@dataclass(frozen=True, slots=True)
class LexicalHit:
    """A chunk found by lexical search.

    ``coverage`` is the share of the distinct query terms the chunk contains.
    """

    chunk: Chunk
    score: float
    coverage: float


class LexicalIndex:
    """BM25 over the searchable text of a fixed set of chunks."""

    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self._chunks = tuple(chunks)
        self._bm25 = Bm25Index([tokenize(chunk.searchable_text()) for chunk in self._chunks])

    def __len__(self) -> int:
        return len(self._chunks)

    @property
    def chunks(self) -> tuple[Chunk, ...]:
        """Return the indexed chunks."""
        return self._chunks

    def search(self, query: str, limit: int, filters: RetrievalFilters) -> list[LexicalHit]:
        """Return the best ``limit`` chunks that share a term with ``query``.

        Only chunks of documents that pass ``filters`` are considered.
        """
        terms = tokenize(query)
        hits = self._bm25.search(
            terms,
            limit,
            allowed=lambda position: filters.matches(self._chunks[position].metadata),
        )
        return [
            LexicalHit(
                chunk=self._chunks[hit.position],
                score=hit.score,
                coverage=self._bm25.coverage(terms, hit.position),
            )
            for hit in hits
        ]
