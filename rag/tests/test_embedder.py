"""Tests for the embedders."""

import math
from collections.abc import Sequence
from pathlib import Path

import pytest

from rag.errors import EmbeddingError
from rag.retrieval.embedder import Embedder, FastEmbedEmbedder, HashingEmbedder


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def test_hashing_embedder_satisfies_the_embedder_protocol() -> None:
    embedder: Embedder = HashingEmbedder(dimension=256)

    assert embedder.dimension == 256
    assert embedder.name == "hashing-256"


def test_hashing_embedder_is_deterministic() -> None:
    text = "Low Suction Pressure on BFP-101"

    assert HashingEmbedder().embed_query(text) == HashingEmbedder().embed_query(text)


def test_hashing_embedder_returns_unit_vectors_of_its_dimension() -> None:
    vector = HashingEmbedder(dimension=512).embed_query("check the strainer differential pressure")

    assert len(vector) == 512
    assert math.sqrt(sum(value * value for value in vector)) == pytest.approx(1.0)


def test_hashing_embedder_embeds_documents_like_queries() -> None:
    embedder = HashingEmbedder()
    texts = ["compressor surge", "bearing temperature"]

    assert embedder.embed_documents(texts) == [embedder.embed_query(text) for text in texts]


def test_hashing_embedder_scores_related_text_above_unrelated_text() -> None:
    embedder = HashingEmbedder()
    query = embedder.embed_query("low suction pressure on the boiler feed pump")
    related = embedder.embed_query("The Low Suction Pressure alarm of the feed pump is raised.")
    unrelated = embedder.embed_query("Regrease the motor bearing every 2000 running hours.")

    assert _cosine(query, related) > 0.3
    assert _cosine(query, related) > 3 * abs(_cosine(query, unrelated))


def test_hashing_embedder_gives_partial_credit_to_word_variants() -> None:
    embedder = HashingEmbedder()

    similarity = _cosine(
        embedder.embed_query("compressors surging"), embedder.embed_query("compressor surge")
    )

    assert 0.2 < similarity < 0.95


def test_hashing_embedder_returns_zero_vector_for_text_without_terms() -> None:
    vector = HashingEmbedder(dimension=64).embed_query("  ?! ")

    assert vector == [0.0] * 64


def test_hashing_embedder_rejects_non_positive_dimension() -> None:
    with pytest.raises(ValueError, match="dimension"):
        HashingEmbedder(dimension=0)


def test_fastembed_embedder_reports_an_unknown_model_as_embedding_error(tmp_path: Path) -> None:
    with pytest.raises(EmbeddingError, match="no-such/model"):
        FastEmbedEmbedder("no-such/model", cache_dir=tmp_path)


@pytest.mark.model
def test_fastembed_embedder_produces_unit_vectors_of_the_model_dimension(
    model_cache: Path,
) -> None:
    embedder = FastEmbedEmbedder(cache_dir=model_cache)

    (document,) = embedder.embed_documents(["Check the suction strainer."])
    query = embedder.embed_query("strainer check")

    assert embedder.name == "BAAI/bge-small-en-v1.5"
    assert embedder.dimension == len(document) == len(query) == 384
    assert math.sqrt(sum(value * value for value in query)) == pytest.approx(1.0, abs=1e-3)
    assert _cosine(document, query) > 0.6
