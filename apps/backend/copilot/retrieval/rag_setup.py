"""Start-up of the document retrieval subsystem for the backend.

The embedder and the vector store are created once and shared between
ingestion and retrieval. Sharing matters for the embedded index, which can be
opened by one client at a time.
"""

from copilot.retrieval.rag_adapter import RagDocumentRetriever
from opskit.logging import get_logger
from rag.ingestion.pipeline import IngestionPipeline
from rag.retrieval.factory import build_embedder, build_retrieval_service, build_vector_store
from rag.settings import RagSettings

logger = get_logger(__name__)


def build_rag_retriever(
    ingest_on_startup: bool, settings: RagSettings | None = None
) -> RagDocumentRetriever:
    """Open the retrieval index and return the retriever over it.

    Args:
        ingest_on_startup: When True the document corpus is ingested first.
            Ingestion is incremental: unchanged documents are skipped, so the
            cost after the first start is small.
        settings: RAG settings; read from the environment when omitted.
    """
    rag_settings = settings if settings is not None else RagSettings()
    embedder = build_embedder(rag_settings)
    store = build_vector_store(rag_settings)
    if ingest_on_startup:
        report = IngestionPipeline(embedder, store, rag_settings).run()
        logger.info(
            "documents_ingested",
            succeeded=report.succeeded,
            total_chunks=report.total_chunks,
            duration_ms=round(report.duration_ms, 1),
        )
    service = build_retrieval_service(rag_settings, embedder=embedder, store=store)
    return RagDocumentRetriever(service)
