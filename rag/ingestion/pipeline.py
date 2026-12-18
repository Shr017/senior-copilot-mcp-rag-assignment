"""Ingestion pipeline: bring the vector index in line with the documents on disk.

A run loads each document, splits it into chunks, scans the chunks for
instruction-like text, embeds them and writes them to the index.

The pipeline keeps no state file. Every chunk in the index carries the content
hash of its document and the name of the embedding model. A run compares those
with the files on disk: an unchanged document is skipped, a changed one is
re-indexed, and the chunks of a document that no longer exists are deleted.
Running the pipeline twice therefore does the work once.
"""

import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from opskit.logging import get_logger
from opskit.timeutil import to_iso, utc_now
from rag.errors import DocumentLoadError
from rag.ingestion.chunker import HeadingAwareChunker, HeadingStyle
from rag.ingestion.injection import scan_for_injection
from rag.ingestion.loaders import LoadedDocument, content_hash, discover_documents, load_document
from rag.models import Chunk, DocumentIngestion, IngestionAction, IngestionReport
from rag.retrieval.embedder import Embedder
from rag.retrieval.vector_store import VectorStore
from rag.settings import RagSettings

CHUNK_ID_NAMESPACE: Final = uuid.uuid5(uuid.NAMESPACE_URL, "urn:ops-copilot:rag:chunk")
MILLISECONDS_PER_SECOND: Final = 1000.0

logger = get_logger(__name__)


def chunk_identifier(source_file: str, chunk_index: int) -> str:
    """Return the identifier of a chunk: a UUIDv5 of its file and position.

    The identifier is the same on every run and every machine, so re-indexing
    a document overwrites its chunks instead of duplicating them.
    """
    return str(uuid.uuid5(CHUNK_ID_NAMESPACE, f"{source_file}#{chunk_index}"))


@dataclass(frozen=True, slots=True)
class _IndexedDocument:
    """What the index currently holds for one source file."""

    doc_id: str
    revision: str
    chunks: int
    quarantined_chunks: int
    versions: frozenset[tuple[str, str]]

    def is_current(self, digest: str, embedding_model: str) -> bool:
        """Return True when every chunk was built from this content and model."""
        return self.versions == {(digest, embedding_model)}


class IngestionPipeline:
    """Index the documents of the configured directory.

    A document that cannot be loaded is reported as failed and does not stop
    the run; its previously indexed chunks, if any, are left in place. A
    failure of the embedder or of the vector store stops the run, because no
    later document could succeed either.
    """

    def __init__(self, embedder: Embedder, store: VectorStore, settings: RagSettings) -> None:
        self._embedder = embedder
        self._store = store
        self._settings = settings
        self._chunker = HeadingAwareChunker(settings.rag_chunk_size, settings.rag_chunk_overlap)

    def run(self, *, rebuild: bool = False) -> IngestionReport:
        """Bring the index in line with the documents and report what was done.

        With ``rebuild`` the collection is dropped first and every document is
        indexed again. That is needed after a change of chunk size or of the
        vector size.

        Raises:
            DocumentLoadError: If the documents directory does not exist.
            EmbeddingError: If the embedder fails.
            VectorStoreError: If the index fails or was built with another
                vector size.
        """
        started_at = utc_now()
        started = time.perf_counter()
        paths = discover_documents(self._settings.document_path)
        if rebuild:
            self._store.recreate_collection(self._embedder.dimension)
        else:
            self._store.ensure_collection(self._embedder.dimension)

        indexed = self._indexed_documents()
        entries = [self._ingest(path, indexed.get(path.name)) for path in paths]
        on_disk = {path.name for path in paths}
        for source_file in sorted(indexed.keys() - on_disk):
            entries.append(self._remove(source_file, indexed[source_file]))

        report = IngestionReport(
            documents_path=str(self._settings.document_path),
            collection=self._settings.vector_collection,
            embedding_model=self._embedder.name,
            started_at=to_iso(started_at),
            finished_at=to_iso(utc_now()),
            duration_ms=(time.perf_counter() - started) * MILLISECONDS_PER_SECOND,
            documents=entries,
            total_chunks=self._store.count(),
        )
        logger.info(
            "ingestion_completed",
            documents_path=report.documents_path,
            collection=report.collection,
            embedding_model=report.embedding_model,
            total_chunks=report.total_chunks,
            duration_ms=round(report.duration_ms, 1),
            **{action.value: len(report.files(action)) for action in IngestionAction},
        )
        return report

    def _indexed_documents(self) -> Mapping[str, _IndexedDocument]:
        by_file: dict[str, list[Chunk]] = {}
        for chunk in self._store.all_chunks():
            by_file.setdefault(chunk.source_file, []).append(chunk)
        return {
            source_file: _IndexedDocument(
                doc_id=chunks[0].metadata.doc_id,
                revision=chunks[0].metadata.revision,
                chunks=len(chunks),
                quarantined_chunks=sum(1 for chunk in chunks if chunk.quarantined),
                versions=frozenset((chunk.content_hash, chunk.embedding_model) for chunk in chunks),
            )
            for source_file, chunks in by_file.items()
        }

    def _ingest(self, path: Path, indexed: _IndexedDocument | None) -> DocumentIngestion:
        try:
            if indexed is not None and indexed.is_current(content_hash(path), self._embedder.name):
                return DocumentIngestion(
                    source_file=path.name,
                    action=IngestionAction.UNCHANGED,
                    doc_id=indexed.doc_id,
                    revision=indexed.revision,
                    chunks=indexed.chunks,
                    quarantined_chunks=indexed.quarantined_chunks,
                )
            document = load_document(path)
            chunks = self._build_chunks(document)
        except DocumentLoadError as error:
            logger.warning("document_failed", source_file=path.name, error=str(error))
            return DocumentIngestion(
                source_file=path.name, action=IngestionAction.FAILED, error=str(error)
            )

        vectors = self._embedder.embed_documents([chunk.searchable_text() for chunk in chunks])
        if indexed is not None:
            self._store.delete_document(document.source_file)
        self._store.upsert(chunks, vectors)
        entry = DocumentIngestion(
            source_file=document.source_file,
            action=IngestionAction.ADDED if indexed is None else IngestionAction.UPDATED,
            doc_id=document.metadata.doc_id,
            revision=document.metadata.revision,
            chunks=len(chunks),
            quarantined_chunks=sum(1 for chunk in chunks if chunk.quarantined),
        )
        logger.info("document_indexed", **entry.model_dump(exclude={"error"}, mode="json"))
        return entry

    def _remove(self, source_file: str, indexed: _IndexedDocument) -> DocumentIngestion:
        self._store.delete_document(source_file)
        logger.info("document_removed", source_file=source_file, chunks=indexed.chunks)
        return DocumentIngestion(
            source_file=source_file,
            action=IngestionAction.REMOVED,
            doc_id=indexed.doc_id,
            revision=indexed.revision,
            chunks=indexed.chunks,
            quarantined_chunks=indexed.quarantined_chunks,
        )

    def _build_chunks(self, document: LoadedDocument) -> list[Chunk]:
        passages = self._chunker.split(
            document.lines,
            title=document.metadata.title,
            heading_style=HeadingStyle.for_format(document.format),
        )
        if not passages:
            raise DocumentLoadError(f"{document.source_file} contains no text")
        chunks: list[Chunk] = []
        for index, passage in enumerate(passages):
            chunk = Chunk(
                chunk_id=chunk_identifier(document.source_file, index),
                chunk_index=index,
                source_file=document.source_file,
                content_hash=document.content_hash,
                embedding_model=self._embedder.name,
                metadata=document.metadata,
                section_path=list(passage.section_path),
                start_line=passage.start_line,
                end_line=passage.end_line,
                page=passage.page,
                text=passage.text,
            )
            # The title and the headings are scanned together with the passage,
            # because all of them are shown to the model with the chunk.
            findings = scan_for_injection(chunk.searchable_text())
            chunks.append(chunk.model_copy(update={"injection_findings": findings}))
        return chunks
