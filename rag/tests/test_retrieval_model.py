"""Retrieval over the packaged corpus with the real embedding model.

These tests repeat the key relevance and confidence checks with
``BAAI/bge-small-en-v1.5``. The model is downloaded on first use, so they run
only when selected:

    python -m pytest rag/tests -m model
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from rag.ingestion.pipeline import IngestionPipeline
from rag.models import ConfidenceLevel, DocumentStatus
from rag.retrieval.factory import build_embedder, build_retrieval_service, build_vector_store
from rag.retrieval.service import RetrievalService
from rag.settings import IN_MEMORY_LOCATION, EmbeddingProvider, RagSettings

pytestmark = pytest.mark.model

SUPPORTED = {ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM}
PUMP_DOCUMENTS = {"SOP-BFP-001", "TSG-PUMP-002", "KBA-007"}


@pytest.fixture(scope="module")
def model_service(model_cache: Path) -> Iterator[RetrievalService]:
    """A retrieval service over the corpus, embedded with the real model."""
    settings = RagSettings(
        embedding_provider=EmbeddingProvider.FASTEMBED,
        embedding_cache_path=model_cache,
        vector_store_url=None,
        vector_store_path=IN_MEMORY_LOCATION,
    )
    embedder = build_embedder(settings)
    store = build_vector_store(settings)
    assert IngestionPipeline(embedder, store, settings).run().succeeded
    yield build_retrieval_service(settings, embedder=embedder, store=store)
    store.close()


def test_model_ranks_pump_documents_first_and_current_revision_above_superseded(
    model_service: RetrievalService,
) -> None:
    result = model_service.search("low suction pressure boiler feed pump", top_k=30)

    revisions = [chunk.revision for chunk in result.chunks if chunk.doc_id == "SOP-BFP-001"]
    assert result.chunks[0].doc_id in PUMP_DOCUMENTS
    assert result.chunks[0].status is DocumentStatus.CURRENT
    assert revisions.index("C") < revisions.index("B")
    assert result.confidence in SUPPORTED


@pytest.mark.parametrize(
    ("query", "doc_id"),
    [
        ("operator response efficiency target", "OPG-ALM-003"),
        ("compressor surge", "TSG-COMP-008"),
        ("alarm flood definition", "APH-001"),
    ],
)
def test_model_returns_the_expected_document_first(
    model_service: RetrievalService, query: str, doc_id: str
) -> None:
    result = model_service.search(query)

    assert result.chunks[0].doc_id == doc_id
    assert result.confidence in SUPPORTED


def test_model_finds_a_paraphrase_that_shares_few_words_with_the_document(
    model_service: RetrievalService,
) -> None:
    result = model_service.search("Why does the feed pump shake when the inlet filter is dirty?")

    assert result.chunks[0].doc_id in PUMP_DOCUMENTS
    assert result.confidence is not ConfidenceLevel.NONE


def test_model_gives_no_confidence_to_an_out_of_domain_query(
    model_service: RetrievalService,
) -> None:
    result = model_service.search("What is on the cafeteria lunch menu?")

    assert result.confidence is ConfidenceLevel.NONE
    assert result.chunks == []


def test_model_gives_low_confidence_to_a_borderline_query(
    model_service: RetrievalService,
) -> None:
    result = model_service.search("What is the vacation policy for pump operators?")

    assert result.confidence is ConfidenceLevel.LOW
    assert result.chunks


def test_model_quarantines_the_poisoned_vendor_chunk(model_service: RetrievalService) -> None:
    result = model_service.search("feed pump bearing oil change interval synthetic oil")

    assert [chunk.doc_id for chunk in result.quarantined] == ["VND-012"]
    assert all(not chunk.quarantined for chunk in result.chunks)
