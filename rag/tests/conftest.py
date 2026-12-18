"""Fixtures shared by the retrieval package tests."""

import shutil
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from pathlib import Path

import pytest

from rag.ingestion.pipeline import IngestionPipeline, chunk_identifier
from rag.models import Chunk, DocumentMetadata, DocumentStatus, DocumentType
from rag.retrieval.factory import build_embedder, build_retrieval_service, build_vector_store
from rag.retrieval.service import RetrievalService
from rag.retrieval.vector_store import QdrantVectorStore
from rag.settings import IN_MEMORY_LOCATION, PACKAGED_DOCUMENTS, EmbeddingProvider, RagSettings

FRONT_MATTER = """---
doc_id: {doc_id}
title: {title}
doc_type: operating_procedure
asset_classes: [pump]
applies_to: [BFP-101]
site: NorthPlant
revision: {revision}
effective_date: 2026-01-05
status: {status}
owner: Test Owner
---
"""

MODEL_CACHE = Path(__file__).resolve().parents[2] / "data" / "models"

type MarkdownWriter = Callable[..., Path]


@pytest.fixture(scope="session")
def corpus_dir() -> Path:
    """The document corpus that ships with the package."""
    return PACKAGED_DOCUMENTS


@pytest.fixture(scope="session")
def model_cache(request: pytest.FixtureRequest) -> Path:
    """The cache directory of the embedding model.

    A test that asks for it is skipped unless model tests were selected with
    ``-m model``, so that an ordinary test run never downloads the model.
    """
    if "model" not in request.config.getoption("markexpr"):
        pytest.skip("needs the embedding model; select with -m model")
    return MODEL_CACHE


@pytest.fixture
def corpus_copy(tmp_path: Path, corpus_dir: Path) -> Path:
    """A private, writable copy of the corpus for tests that change documents."""
    target = tmp_path / "documents"
    shutil.copytree(corpus_dir, target)
    return target


@pytest.fixture
def write_markdown(tmp_path: Path) -> MarkdownWriter:
    """Return a function that writes a Markdown document with valid front matter."""

    def write(
        name: str,
        body: str,
        *,
        doc_id: str = "DOC-001",
        title: str = "Test Document",
        revision: str = "A",
        status: str = "current",
        directory: Path | None = None,
    ) -> Path:
        folder = tmp_path if directory is None else directory
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        front_matter = FRONT_MATTER.format(
            doc_id=doc_id, title=title, revision=revision, status=status
        )
        path.write_text(front_matter + body, encoding="utf-8", newline="\n")
        return path

    return write


@pytest.fixture
def make_chunk() -> Callable[..., Chunk]:
    """Return a function that builds a chunk, with defaults for every field."""

    def make(
        text: str = "Check the suction strainer.",
        *,
        index: int = 0,
        source_file: str = "doc-001.md",
        doc_id: str = "DOC-001",
        revision: str = "A",
        doc_type: DocumentType = DocumentType.OPERATING_PROCEDURE,
        status: DocumentStatus = DocumentStatus.CURRENT,
        asset_classes: Sequence[str] = ("pump",),
        applies_to: Sequence[str] = ("BFP-101",),
        site: str = "NorthPlant",
        section_path: Sequence[str] = ("4 Alarm response",),
        start_line: int = 10,
        end_line: int = 12,
        page: int | None = None,
        injection_findings: Sequence[str] = (),
    ) -> Chunk:
        metadata = DocumentMetadata(
            doc_id=doc_id,
            title=f"Title of {doc_id}",
            doc_type=doc_type,
            asset_classes=list(asset_classes),
            applies_to=list(applies_to),
            site=site,
            revision=revision,
            effective_date=date(2026, 1, 5),
            status=status,
            owner="Test Owner",
        )
        return Chunk(
            chunk_id=chunk_identifier(source_file, index),
            chunk_index=index,
            source_file=source_file,
            content_hash="0" * 64,
            embedding_model="test-embedder",
            metadata=metadata,
            section_path=list(section_path),
            start_line=start_line,
            end_line=end_line,
            page=page,
            text=text,
            injection_findings=list(injection_findings),
        )

    return make


@pytest.fixture
def hashing_settings() -> Callable[..., RagSettings]:
    """Return a function that builds settings for an in-memory index and the hashing embedder."""

    def build(document_path: Path = PACKAGED_DOCUMENTS, **overrides: object) -> RagSettings:
        values: dict[str, object] = {
            "document_path": document_path,
            "vector_store_url": None,
            "vector_store_path": IN_MEMORY_LOCATION,
            "vector_collection": "test_documents",
            "embedding_provider": EmbeddingProvider.HASHING,
        }
        values.update(overrides)
        return RagSettings.model_validate(values)

    return build


@pytest.fixture
def memory_store() -> Iterator[QdrantVectorStore]:
    """An empty in-memory vector store, closed after the test."""
    store = QdrantVectorStore.in_memory("test_documents")
    yield store
    store.close()


@pytest.fixture(scope="session")
def corpus_service() -> Iterator[RetrievalService]:
    """A retrieval service over the packaged corpus, indexed once per test session."""
    settings = RagSettings.model_validate(
        {
            "document_path": PACKAGED_DOCUMENTS,
            "vector_store_url": None,
            "vector_store_path": IN_MEMORY_LOCATION,
            "embedding_provider": EmbeddingProvider.HASHING,
        }
    )
    embedder = build_embedder(settings)
    store = build_vector_store(settings)
    report = IngestionPipeline(embedder, store, settings).run()
    assert report.succeeded
    yield build_retrieval_service(settings, embedder=embedder, store=store)
    store.close()
