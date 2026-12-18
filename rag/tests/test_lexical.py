"""Tests for lexical search over chunks."""

from collections.abc import Callable

import pytest

from rag.models import Chunk, DocumentStatus, RetrievalFilters
from rag.retrieval.lexical import LexicalIndex


@pytest.fixture
def index(make_chunk: Callable[..., Chunk]) -> LexicalIndex:
    return LexicalIndex(
        [
            make_chunk("Check the suction strainer of BFP-101.", source_file="sop.md"),
            make_chunk(
                "Check the suction strainer, limit 0.8 bar.",
                source_file="sop-old.md",
                status=DocumentStatus.SUPERSEDED,
            ),
            make_chunk(
                "Surge reverses the flow.",
                source_file="tsg.md",
                doc_id="TSG-8",
                asset_classes=("compressor",),
                section_path=("2 Compressor surge",),
            ),
        ]
    )


def test_lexical_search_finds_chunks_by_exact_terms(index: LexicalIndex) -> None:
    hits = index.search("BFP-101 strainer", limit=5, filters=RetrievalFilters())

    assert [hit.chunk.source_file for hit in hits] == ["sop.md", "sop-old.md"]
    assert hits[0].coverage == 1.0
    assert hits[1].coverage == 0.5
    assert hits[0].score > hits[1].score


def test_lexical_search_matches_the_document_number_and_headings(index: LexicalIndex) -> None:
    by_number = index.search("TSG-8", limit=5, filters=RetrievalFilters())
    by_heading = index.search("compressor", limit=5, filters=RetrievalFilters())

    assert [hit.chunk.source_file for hit in by_number] == ["tsg.md"]
    assert [hit.chunk.source_file for hit in by_heading] == ["tsg.md"]


def test_lexical_search_applies_the_metadata_filters(index: LexicalIndex) -> None:
    current_only = RetrievalFilters(include_superseded=False)
    compressors = RetrievalFilters(asset_classes=["compressor"])

    assert [hit.chunk.source_file for hit in index.search("suction strainer", 5, current_only)] == [
        "sop.md"
    ]
    assert index.search("suction strainer", 5, compressors) == []


def test_lexical_search_without_matching_terms_returns_nothing(index: LexicalIndex) -> None:
    assert index.search("cafeteria menu", limit=5, filters=RetrievalFilters()) == []
    assert index.search("", limit=5, filters=RetrievalFilters()) == []
