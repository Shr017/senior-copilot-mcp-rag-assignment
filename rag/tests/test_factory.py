"""Tests for the factories that wire components from settings."""

from pathlib import Path

import pytest

from rag.retrieval.embedder import HashingEmbedder
from rag.retrieval.factory import build_embedder, build_retrieval_service, build_vector_store
from rag.retrieval.service import RetrievalService
from rag.retrieval.vector_store import QdrantVectorStore
from rag.settings import (
    DEFAULT_EMBEDDING_MODEL,
    PACKAGED_DOCUMENTS,
    EmbeddingProvider,
    RagSettings,
)

ENVIRONMENT_VARIABLES = (
    "DOCUMENT_PATH",
    "VECTOR_STORE_URL",
    "VECTOR_STORE_PATH",
    "VECTOR_COLLECTION",
    "EMBEDDING_PROVIDER",
    "EMBEDDING_MODEL",
    "EMBEDDING_CACHE_PATH",
    "RAG_TOP_K",
    "RAG_CHUNK_SIZE",
    "RAG_CHUNK_OVERLAP",
    "RAG_MIN_DENSE_SCORE",
    "RAG_STRONG_DENSE_SCORE",
    "RAG_MIN_LEXICAL_COVERAGE",
    "RAG_STRONG_LEXICAL_COVERAGE",
    "LOG_LEVEL",
)


@pytest.fixture
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in ENVIRONMENT_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_settings_defaults(clean_environment: pytest.MonkeyPatch) -> None:
    settings = RagSettings()

    assert settings.document_path == PACKAGED_DOCUMENTS
    assert settings.vector_store_url is None
    assert settings.vector_store_path == "data/qdrant"
    assert settings.vector_collection == "plant_documents"
    assert settings.embedding_provider is EmbeddingProvider.FASTEMBED
    assert settings.embedding_model == DEFAULT_EMBEDDING_MODEL == "BAAI/bge-small-en-v1.5"
    assert settings.embedding_cache_path == Path("data/models")
    assert (settings.rag_top_k, settings.rag_chunk_size, settings.rag_chunk_overlap) == (
        6,
        1200,
        200,
    )


def test_settings_read_the_documented_environment_variables(
    clean_environment: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clean_environment.setenv("DOCUMENT_PATH", str(tmp_path))
    clean_environment.setenv("VECTOR_STORE_URL", "http://qdrant:6333")
    clean_environment.setenv("VECTOR_STORE_PATH", "elsewhere")
    clean_environment.setenv("VECTOR_COLLECTION", "docs")
    clean_environment.setenv("EMBEDDING_PROVIDER", "hashing")
    clean_environment.setenv("EMBEDDING_MODEL", "some/model")
    clean_environment.setenv("RAG_TOP_K", "4")
    clean_environment.setenv("RAG_CHUNK_SIZE", "800")
    clean_environment.setenv("RAG_CHUNK_OVERLAP", "100")

    settings = RagSettings()

    assert settings.document_path == tmp_path
    assert settings.vector_store_url == "http://qdrant:6333"
    assert settings.vector_store_path == "elsewhere"
    assert settings.vector_collection == "docs"
    assert settings.embedding_provider is EmbeddingProvider.HASHING
    assert settings.embedding_model == "some/model"
    assert (settings.rag_top_k, settings.rag_chunk_size, settings.rag_chunk_overlap) == (
        4,
        800,
        100,
    )


def test_settings_treat_an_empty_variable_as_unset(clean_environment: pytest.MonkeyPatch) -> None:
    clean_environment.setenv("VECTOR_STORE_URL", "")
    clean_environment.setenv("RAG_MIN_DENSE_SCORE", "")

    settings = RagSettings()

    assert settings.vector_store_url is None
    assert settings.rag_min_dense_score is None


def test_settings_reject_overlap_not_smaller_than_chunk_size() -> None:
    with pytest.raises(ValueError, match="RAG_CHUNK_OVERLAP"):
        RagSettings(rag_chunk_size=300, rag_chunk_overlap=300)


def test_build_embedder_returns_the_hashing_embedder_on_request() -> None:
    embedder = build_embedder(RagSettings(embedding_provider=EmbeddingProvider.HASHING))

    assert isinstance(embedder, HashingEmbedder)


def test_build_vector_store_in_memory() -> None:
    store = build_vector_store(RagSettings(vector_store_url=None, vector_store_path=":memory:"))

    try:
        assert isinstance(store, QdrantVectorStore)
        assert store.count() == 0
    finally:
        store.close()


def test_build_vector_store_embedded_creates_the_directory(tmp_path: Path) -> None:
    location = tmp_path / "index"
    store = build_vector_store(RagSettings(vector_store_url=None, vector_store_path=str(location)))

    try:
        store.ensure_collection(8)
        assert location.is_dir()
    finally:
        store.close()


def test_build_vector_store_prefers_the_server_url(monkeypatch: pytest.MonkeyPatch) -> None:
    selected: list[tuple[str, str]] = []

    def fake_server(url: str, collection: str) -> str:
        selected.append((url, collection))
        return "server-store"

    monkeypatch.setattr(QdrantVectorStore, "server", fake_server)
    settings = RagSettings(
        vector_store_url="http://qdrant:6333", vector_store_path=":memory:", vector_collection="c"
    )

    assert build_vector_store(settings) == "server-store"
    assert selected == [("http://qdrant:6333", "c")]


def test_build_retrieval_service_uses_the_components_it_is_given() -> None:
    settings = RagSettings(
        embedding_provider=EmbeddingProvider.HASHING,
        vector_store_url=None,
        vector_store_path=":memory:",
    )
    store = build_vector_store(settings)

    try:
        service = build_retrieval_service(settings, embedder=HashingEmbedder(), store=store)
        assert isinstance(service, RetrievalService)
        assert service.list_documents() == []
    finally:
        store.close()


def test_build_retrieval_service_builds_its_own_components() -> None:
    settings = RagSettings(
        embedding_provider=EmbeddingProvider.HASHING,
        vector_store_url=None,
        vector_store_path=":memory:",
    )

    service = build_retrieval_service(settings)

    assert service.search("anything at all").chunks == []
