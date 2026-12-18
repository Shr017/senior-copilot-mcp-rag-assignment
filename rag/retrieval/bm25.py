"""Okapi BM25 lexical ranking over an in-memory collection of token lists.

The index is small (a few hundred chunks) and is rebuilt from the vector
store, so a plain inverted index in memory is enough. The inverse document
frequency uses the "plus one" form, which is never negative.
"""

import math
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

DEFAULT_K1: Final = 1.5
DEFAULT_B: Final = 0.75


@dataclass(frozen=True, slots=True)
class Bm25Hit:
    """A matching document: its position in the indexed sequence and its score."""

    position: int
    score: float


class Bm25Index:
    """BM25 scores for a fixed sequence of tokenized documents.

    ``k1`` controls how quickly repeated occurrences of a term stop adding to
    the score. ``b`` controls how strongly long documents are penalised.
    """

    def __init__(
        self,
        documents: Sequence[Sequence[str]],
        *,
        k1: float = DEFAULT_K1,
        b: float = DEFAULT_B,
    ) -> None:
        self._k1 = k1
        self._b = b
        self._frequencies = [Counter(document) for document in documents]
        self._lengths = [len(document) for document in documents]
        self._average_length = sum(self._lengths) / len(documents) if documents else 0.0
        self._postings: dict[str, list[int]] = {}
        for position, frequencies in enumerate(self._frequencies):
            for term in frequencies:
                self._postings.setdefault(term, []).append(position)

    def __len__(self) -> int:
        return len(self._lengths)

    def score(self, query_terms: Sequence[str], position: int) -> float:
        """Return the BM25 score of the document at ``position`` for the query.

        A term repeated in the query is counted once.
        """
        frequencies = self._frequencies[position]
        length_norm = self._k1 * (
            1.0 - self._b + self._b * self._lengths[position] / self._average_length
        )
        total = 0.0
        for term in set(query_terms):
            frequency = frequencies.get(term, 0)
            if frequency:
                saturation = frequency * (self._k1 + 1.0) / (frequency + length_norm)
                total += self._idf(term) * saturation
        return total

    def search(
        self,
        query_terms: Sequence[str],
        limit: int,
        allowed: Callable[[int], bool] | None = None,
    ) -> list[Bm25Hit]:
        """Return the best ``limit`` documents that share a term with the query.

        ``allowed`` restricts the search to the positions it accepts, which is
        how metadata filters are applied to lexical search. Equal scores are
        ordered by position.
        """
        candidates: set[int] = set()
        for term in set(query_terms):
            candidates.update(self._postings.get(term, ()))
        if allowed is not None:
            candidates = {position for position in candidates if allowed(position)}
        hits = [Bm25Hit(position, self.score(query_terms, position)) for position in candidates]
        hits.sort(key=lambda hit: (-hit.score, hit.position))
        return hits[:limit]

    def coverage(self, query_terms: Sequence[str], position: int) -> float:
        """Return the share of distinct query terms present in one document."""
        distinct = set(query_terms)
        if not distinct:
            return 0.0
        frequencies = self._frequencies[position]
        return sum(1 for term in distinct if term in frequencies) / len(distinct)

    def _idf(self, term: str) -> float:
        containing = len(self._postings.get(term, ()))
        return math.log(1.0 + (len(self) - containing + 0.5) / (containing + 0.5))
