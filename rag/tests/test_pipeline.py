"""Tests for the ingestion pipeline: first run, idempotence and change handling."""

import json
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from rag.errors import DocumentLoadError
from rag.ingestion.loaders import content_hash
from rag.ingestion.pipeline import IngestionPipeline, chunk_identifier
from rag.models import IngestionAction
from rag.retrieval.embedder import HashingEmbedder
from rag.retrieval.vector_store import QdrantVectorStore
from rag.settings import RagSettings

CORPUS_SIZE = 14
NEW_SECTION = "\n## 9 Addendum\n\nThe strainer basket was replaced with a finer mesh in June.\n"


class CountingEmbedder:
    """A hashing embedder that records how many texts it was asked to embed."""

    def __init__(self, name: str | None = None) -> None:
        self._inner = HashingEmbedder()
        self._name = name
        self.documents_embedded = 0

    @property
    def name(self) -> str:
        return self._inner.name if self._name is None else self._name

    @property
    def dimension(self) -> int:
        return self._inner.dimension

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.documents_embedded += len(texts)
        return self._inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._inner.embed_query(text)


@pytest.fixture
def pipeline(
    corpus_copy: Path,
    memory_store: QdrantVectorStore,
    hashing_settings: Callable[..., RagSettings],
) -> IngestionPipeline:
    return IngestionPipeline(HashingEmbedder(), memory_store, hashing_settings(corpus_copy))


def test_chunk_identifier_is_a_deterministic_uuid5() -> None:
    identifier = chunk_identifier("sop-bfp-001-rev-c.md", 3)

    assert identifier == chunk_identifier("sop-bfp-001-rev-c.md", 3)
    assert identifier != chunk_identifier("sop-bfp-001-rev-c.md", 4)
    assert identifier != chunk_identifier("sop-bfp-001-rev-b.md", 3)
    assert uuid.UUID(identifier).version == 5


def test_first_run_indexes_every_document(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore, corpus_copy: Path
) -> None:
    report = pipeline.run()

    chunks = memory_store.all_chunks()
    assert report.succeeded
    assert len(report.files(IngestionAction.ADDED)) == CORPUS_SIZE
    assert report.total_chunks == len(chunks) == sum(entry.chunks for entry in report.documents)
    assert report.embedding_model == "hashing-2048"
    assert {chunk.embedding_model for chunk in chunks} == {"hashing-2048"}
    assert all(
        chunk.content_hash == content_hash(corpus_copy / chunk.source_file) for chunk in chunks
    )
    assert all(
        chunk.chunk_id == chunk_identifier(chunk.source_file, chunk.chunk_index) for chunk in chunks
    )


def test_first_run_flags_only_the_poisoned_vendor_bulletin(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore
) -> None:
    report = pipeline.run()

    flagged = [chunk for chunk in memory_store.all_chunks() if chunk.quarantined]
    by_file = {entry.source_file: entry for entry in report.documents}

    assert [chunk.source_file for chunk in flagged] == ["vnd-012.md"]
    assert flagged[0].section_path == ["4 Recommendations", "4.2 Oil change interval"]
    assert {"instruction_override", "secret_disclosure", "unapproved_action"} <= set(
        flagged[0].injection_findings
    )
    assert by_file["vnd-012.md"].quarantined_chunks == 1
    assert sum(entry.quarantined_chunks for entry in report.documents) == 1


def test_second_run_skips_every_document_and_embeds_nothing(
    corpus_copy: Path,
    memory_store: QdrantVectorStore,
    hashing_settings: Callable[..., RagSettings],
) -> None:
    embedder = CountingEmbedder()
    pipeline = IngestionPipeline(embedder, memory_store, hashing_settings(corpus_copy))
    first = pipeline.run()
    before = sorted(chunk.chunk_id for chunk in memory_store.all_chunks())
    embedded_by_first_run = embedder.documents_embedded

    second = pipeline.run()

    assert len(second.files(IngestionAction.UNCHANGED)) == CORPUS_SIZE
    assert embedder.documents_embedded == embedded_by_first_run == first.total_chunks
    assert sorted(chunk.chunk_id for chunk in memory_store.all_chunks()) == before
    assert second.total_chunks == first.total_chunks
    assert {entry.source_file: entry.chunks for entry in second.documents} == {
        entry.source_file: entry.chunks for entry in first.documents
    }


def test_changed_document_is_reindexed_and_others_are_skipped(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore, corpus_copy: Path
) -> None:
    pipeline.run()
    path = corpus_copy / "kba-007.md"
    path.write_text(path.read_text(encoding="utf-8") + NEW_SECTION, encoding="utf-8", newline="\n")

    report = pipeline.run()

    chunks = [chunk for chunk in memory_store.all_chunks() if chunk.source_file == "kba-007.md"]
    assert report.files(IngestionAction.UPDATED) == ["kba-007.md"]
    assert len(report.files(IngestionAction.UNCHANGED)) == CORPUS_SIZE - 1
    assert {chunk.content_hash for chunk in chunks} == {content_hash(path)}
    assert any("finer mesh" in chunk.text for chunk in chunks)


def test_shortened_document_leaves_no_stale_chunks(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore, corpus_copy: Path
) -> None:
    pipeline.run()
    path = corpus_copy / "kba-007.md"
    shortened = path.read_text(encoding="utf-8").split("## 3 Why it happens")[0]
    path.write_text(shortened, encoding="utf-8", newline="\n")

    report = pipeline.run()

    chunks = [chunk for chunk in memory_store.all_chunks() if chunk.source_file == "kba-007.md"]
    assert report.files(IngestionAction.UPDATED) == ["kba-007.md"]
    assert [chunk.section_path for chunk in chunks] == [["1 Summary"], ["2 The pattern"]]
    assert report.total_chunks == memory_store.count()


def test_sidecar_change_alone_reindexes_the_document(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore, corpus_copy: Path
) -> None:
    pipeline.run()
    sidecar = corpus_copy / "trn-011.meta.json"
    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    sidecar.write_text(json.dumps({**metadata, "revision": "B"}), encoding="utf-8")

    report = pipeline.run()

    revisions = {
        chunk.metadata.revision
        for chunk in memory_store.all_chunks()
        if chunk.source_file == "trn-011.txt"
    }
    assert report.files(IngestionAction.UPDATED) == ["trn-011.txt"]
    assert revisions == {"B"}


def test_added_document_is_indexed(
    pipeline: IngestionPipeline,
    memory_store: QdrantVectorStore,
    corpus_copy: Path,
    write_markdown: Callable[..., Path],
) -> None:
    pipeline.run()
    write_markdown(
        "kba-099.md",
        "\n## 1 Summary\n\nThe deaerator vent condenser was found blocked.\n",
        doc_id="KBA-099",
        directory=corpus_copy,
    )

    report = pipeline.run()

    assert report.files(IngestionAction.ADDED) == ["kba-099.md"]
    assert len(report.files(IngestionAction.UNCHANGED)) == CORPUS_SIZE
    assert any(chunk.metadata.doc_id == "KBA-099" for chunk in memory_store.all_chunks())


def test_removed_document_is_deleted_from_the_index(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore, corpus_copy: Path
) -> None:
    first = pipeline.run()
    (corpus_copy / "mnt-motor-009.md").unlink()

    report = pipeline.run()

    removed = next(entry for entry in report.documents if entry.action is IngestionAction.REMOVED)
    assert removed.source_file == "mnt-motor-009.md"
    assert removed.doc_id == "MNT-MOTOR-009"
    assert not any(chunk.source_file == "mnt-motor-009.md" for chunk in memory_store.all_chunks())
    assert report.total_chunks == first.total_chunks - removed.chunks
    assert report.succeeded


def test_invalid_document_fails_alone_and_is_reported(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore, corpus_copy: Path
) -> None:
    (corpus_copy / "broken.md").write_text("# No front matter\n\nText.\n", encoding="utf-8")

    report = pipeline.run()

    failed = next(entry for entry in report.documents if entry.action is IngestionAction.FAILED)
    assert not report.succeeded
    assert failed.source_file == "broken.md"
    assert failed.error is not None
    assert "front matter" in failed.error
    assert len(report.files(IngestionAction.ADDED)) == CORPUS_SIZE
    assert not any(chunk.source_file == "broken.md" for chunk in memory_store.all_chunks())


def test_document_that_becomes_invalid_keeps_its_indexed_chunks(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore, corpus_copy: Path
) -> None:
    first = pipeline.run()
    (corpus_copy / "esc-006.md").write_text("no front matter any more\n", encoding="utf-8")

    report = pipeline.run()

    assert report.files(IngestionAction.FAILED) == ["esc-006.md"]
    assert report.total_chunks == first.total_chunks
    assert any(chunk.source_file == "esc-006.md" for chunk in memory_store.all_chunks())


def test_rebuild_indexes_everything_again(
    pipeline: IngestionPipeline, memory_store: QdrantVectorStore
) -> None:
    first = pipeline.run()

    report = pipeline.run(rebuild=True)

    assert len(report.files(IngestionAction.ADDED)) == CORPUS_SIZE
    assert report.total_chunks == first.total_chunks == memory_store.count()


def test_change_of_embedding_model_reindexes_every_document(
    corpus_copy: Path,
    memory_store: QdrantVectorStore,
    hashing_settings: Callable[..., RagSettings],
) -> None:
    settings = hashing_settings(corpus_copy)
    IngestionPipeline(HashingEmbedder(), memory_store, settings).run()

    report = IngestionPipeline(CountingEmbedder("another-model"), memory_store, settings).run()

    assert len(report.files(IngestionAction.UPDATED)) == CORPUS_SIZE
    assert {chunk.embedding_model for chunk in memory_store.all_chunks()} == {"another-model"}


def test_run_rejects_a_missing_documents_directory(
    tmp_path: Path,
    memory_store: QdrantVectorStore,
    hashing_settings: Callable[..., RagSettings],
) -> None:
    pipeline = IngestionPipeline(
        HashingEmbedder(), memory_store, hashing_settings(tmp_path / "absent")
    )

    with pytest.raises(DocumentLoadError, match="not a directory"):
        pipeline.run()


def test_report_carries_utc_timestamps_and_duration(pipeline: IngestionPipeline) -> None:
    report = pipeline.run()

    assert report.started_at.endswith("Z")
    assert report.finished_at.endswith("Z")
    assert report.started_at <= report.finished_at
    assert report.duration_ms > 0
