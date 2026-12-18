"""Factories that build the retrieval components from settings.

This is the one place that knows which implementation belongs to which
setting. Everything else depends on the ``Embedder`` and ``VectorStore`` ports.
"""

from pathlib import Path

from rag.retrieval.embedder import Embedder, FastEmbedEmbedder, HashingEmbedder
from rag.retrieval.service import RetrievalService
from rag.retrieval.vector_store import QdrantVectorStore, VectorStore
from rag.settings import IN_MEMORY_LOCATION, EmbeddingProvider, RagSettings


def build_embedder(settings: RagSettings) -> Embedder:
    """Return the embedder selected by ``EMBEDDING_PROVIDER``.

    Raises:
        EmbeddingError: If the embedding model cannot be loaded.
    """
    if settings.embedding_provider is EmbeddingProvider.HASHING:
        return HashingEmbedder()
    return FastEmbedEmbedder(settings.embedding_model, settings.embedding_cache_path)


def build_vector_store(settings: RagSettings) -> VectorStore:
    """Return the vector store selected by the settings.

    ``VECTOR_STORE_URL`` selects a Qdrant server. Otherwise the store is
    embedded in the process, in the directory ``VECTOR_STORE_PATH`` or in
    memory when that is ``:memory:``.

    Raises:
        VectorStoreError: If the storage directory cannot be opened, for
            example because another process has it open.
    """
    if settings.vector_store_url:
        return QdrantVectorStore.server(settings.vector_store_url, settings.vector_collection)
    if settings.vector_store_path == IN_MEMORY_LOCATION:
        return QdrantVectorStore.in_memory(settings.vector_collection)
    return QdrantVectorStore.embedded(Path(settings.vector_store_path), settings.vector_collection)


def build_retrieval_service(
    settings: RagSettings,
    *,
    embedder: Embedder | None = None,
    store: VectorStore | None = None,
) -> RetrievalService:
    """Return a retrieval service wired from the settings.

    Pass ``embedder`` and ``store`` to share them with an ingestion pipeline.
    That is required with an embedded store on disk, whose directory can be
    opened only once, and it avoids loading the embedding model twice.
    """
    return RetrievalService(
        embedder=build_embedder(settings) if embedder is None else embedder,
        store=build_vector_store(settings) if store is None else store,
        settings=settings,
    )
