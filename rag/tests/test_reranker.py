"""Tests for the metadata reranker."""

from collections.abc import Callable

import pytest

from rag.models import Chunk, DocumentStatus, RetrievalContext
from rag.retrieval.reranker import Candidate, MetadataReranker

BASE_SCORE = 0.03


def _candidate(chunk: Chunk, fused_score: float = BASE_SCORE) -> Candidate:
    return Candidate(
        chunk=chunk,
        dense_score=0.5,
        lexical_score=2.0,
        fused_score=fused_score,
        rerank_score=fused_score,
    )


@pytest.fixture
def reranker() -> MetadataReranker:
    return MetadataReranker(
        asset_tag_boost=0.10, asset_class_boost=0.05, superseded_penalty=0.25, max_per_section=2
    )


def test_rerank_without_context_keeps_fused_order(
    reranker: MetadataReranker, make_chunk: Callable[..., Chunk]
) -> None:
    low = _candidate(make_chunk(source_file="a.md"), 0.01)
    high = _candidate(make_chunk(source_file="b.md"), 0.02)

    ranked = reranker.rerank([low, high], RetrievalContext())

    assert [candidate.chunk.source_file for candidate in ranked] == ["b.md", "a.md"]
    assert [candidate.rerank_score for candidate in ranked] == [0.02, 0.01]


def test_rerank_boosts_a_document_that_names_the_asset_tag(
    reranker: MetadataReranker, make_chunk: Callable[..., Chunk]
) -> None:
    named = _candidate(make_chunk(source_file="named.md", applies_to=("BFP-101",)))
    other = _candidate(make_chunk(source_file="other.md", applies_to=("PP-420",)))

    ranked = reranker.rerank([other, named], RetrievalContext(asset_tags=["bfp-101"]))

    assert ranked[0].chunk.source_file == "named.md"
    assert ranked[0].rerank_score == pytest.approx(BASE_SCORE * 1.10)
    assert ranked[1].rerank_score == pytest.approx(BASE_SCORE)
    assert ranked[0].fused_score == BASE_SCORE


def test_rerank_boosts_a_document_of_the_asset_class(
    reranker: MetadataReranker, make_chunk: Callable[..., Chunk]
) -> None:
    pump = _candidate(make_chunk(source_file="pump.md", asset_classes=("pump",)))
    general = _candidate(make_chunk(source_file="general.md", asset_classes=("general",)))

    ranked = reranker.rerank([general, pump], RetrievalContext(asset_classes=["Pump"]))

    assert ranked[0].chunk.source_file == "pump.md"
    assert ranked[0].rerank_score == pytest.approx(BASE_SCORE * 1.05)


def test_rerank_applies_tag_and_class_boosts_together(
    reranker: MetadataReranker, make_chunk: Callable[..., Chunk]
) -> None:
    candidate = _candidate(make_chunk())
    context = RetrievalContext(asset_tags=["BFP-101"], asset_classes=["pump"])

    (ranked,) = reranker.rerank([candidate], context)

    assert ranked.rerank_score == pytest.approx(BASE_SCORE * 1.15)


def test_rerank_penalises_a_superseded_revision(
    reranker: MetadataReranker, make_chunk: Callable[..., Chunk]
) -> None:
    old = _candidate(
        make_chunk(source_file="rev-b.md", revision="B", status=DocumentStatus.SUPERSEDED), 0.032
    )
    new = _candidate(make_chunk(source_file="rev-c.md", revision="C"), 0.030)

    ranked = reranker.rerank([old, new], RetrievalContext())

    assert [candidate.chunk.source_file for candidate in ranked] == ["rev-c.md", "rev-b.md"]
    assert ranked[1].rerank_score == pytest.approx(0.032 * 0.75)


def test_rerank_keeps_at_most_n_chunks_per_document_section(
    reranker: MetadataReranker, make_chunk: Callable[..., Chunk]
) -> None:
    same_section = [
        _candidate(make_chunk(index=index, section_path=("4 Alarm response",)), 0.03 - index / 1000)
        for index in range(3)
    ]
    other_section = _candidate(make_chunk(index=7, section_path=("5 Changeover",)), 0.001)
    other_document = _candidate(
        make_chunk(index=0, source_file="other.md", section_path=("4 Alarm response",)), 0.0005
    )

    ranked = reranker.rerank([*same_section, other_section, other_document], RetrievalContext())

    assert [(candidate.chunk.source_file, candidate.chunk.chunk_index) for candidate in ranked] == [
        ("doc-001.md", 0),
        ("doc-001.md", 1),
        ("doc-001.md", 7),
        ("other.md", 0),
    ]


def test_rerank_orders_equal_scores_by_chunk_identifier(
    reranker: MetadataReranker, make_chunk: Callable[..., Chunk]
) -> None:
    candidates = [_candidate(make_chunk(source_file=name)) for name in ("b.md", "a.md", "c.md")]

    ranked = reranker.rerank(candidates, RetrievalContext())

    identifiers = [candidate.chunk.chunk_id for candidate in ranked]
    assert identifiers == sorted(identifiers)


def test_reranker_rejects_invalid_parameters() -> None:
    with pytest.raises(ValueError, match="max_per_section"):
        MetadataReranker(max_per_section=0)
    with pytest.raises(ValueError, match="superseded_penalty"):
        MetadataReranker(superseded_penalty=1.5)
