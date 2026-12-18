"""Tests for the Okapi BM25 index against scores worked out by hand."""

import math

import pytest

from rag.retrieval.bm25 import Bm25Index

K1 = 1.5
B = 0.75
DOCUMENTS = [
    ["pump", "suction", "pressure", "low"],
    ["pump", "bearing", "temperature", "high", "high"],
    ["compressor", "surge"],
]
AVERAGE_LENGTH = (4 + 5 + 2) / 3


def _idf(documents_with_term: int) -> float:
    return math.log(1 + (len(DOCUMENTS) - documents_with_term + 0.5) / (documents_with_term + 0.5))


def _term_weight(frequency: int, length: int) -> float:
    norm = K1 * (1 - B + B * length / AVERAGE_LENGTH)
    return frequency * (K1 + 1) / (frequency + norm)


@pytest.fixture
def index() -> Bm25Index:
    return Bm25Index(DOCUMENTS, k1=K1, b=B)


def test_score_matches_hand_computed_value_for_two_terms(index: Bm25Index) -> None:
    # idf(suction) = ln(1 + 2.5 / 1.5) = 0.980829, idf(pump) = ln(1 + 1.5 / 2.5) = 0.470004.
    # Length norm = 1.5 * (0.25 + 0.75 * 4 / 3.666667) = 1.602273.
    # Term weight at tf 1 = 2.5 / (1 + 1.602273) = 0.960699.
    # Score = (0.980829 + 0.470004) * 0.960699 = 1.393813.
    expected = _idf(1) * _term_weight(1, 4) + _idf(2) * _term_weight(1, 4)

    assert expected == pytest.approx(1.393813, abs=1e-6)
    assert index.score(["suction", "pump"], 0) == pytest.approx(expected)


def test_score_saturates_with_term_frequency(index: Bm25Index) -> None:
    expected = _idf(1) * _term_weight(2, 5)

    assert index.score(["high"], 1) == pytest.approx(expected)
    assert expected < 2 * _idf(1) * _term_weight(1, 5)


def test_score_counts_a_repeated_query_term_once(index: Bm25Index) -> None:
    assert index.score(["surge", "surge"], 2) == pytest.approx(index.score(["surge"], 2))


def test_score_is_zero_without_a_matching_term(index: Bm25Index) -> None:
    assert index.score(["turbine"], 0) == 0.0


def test_search_orders_by_score_and_omits_non_matching_documents(index: Bm25Index) -> None:
    hits = index.search(["pump", "suction"], limit=10)

    assert [hit.position for hit in hits] == [0, 1]
    assert hits[0].score > hits[1].score > 0


def test_search_honours_limit(index: Bm25Index) -> None:
    assert len(index.search(["pump"], limit=1)) == 1


def test_search_skips_documents_rejected_by_predicate(index: Bm25Index) -> None:
    hits = index.search(["pump"], limit=10, allowed=lambda position: position != 0)

    assert [hit.position for hit in hits] == [1]


def test_search_breaks_ties_by_position() -> None:
    index = Bm25Index([["surge"], ["surge"]])

    assert [hit.position for hit in index.search(["surge"], limit=2)] == [0, 1]


def test_coverage_is_share_of_distinct_query_terms_in_document(index: Bm25Index) -> None:
    assert index.coverage(["pump", "suction", "surge", "pump"], 0) == pytest.approx(2 / 3)
    assert index.coverage([], 0) == 0.0


def test_empty_index_returns_no_hits() -> None:
    index = Bm25Index([])

    assert len(index) == 0
    assert index.search(["pump"], limit=5) == []
