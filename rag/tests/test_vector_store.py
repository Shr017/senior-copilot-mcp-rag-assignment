"""Tests for the Qdrant vector store in embedded mode."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from qdrant_client import QdrantClient, models

from rag.errors import VectorStoreError
from rag.models import Chunk, DocumentStatus, DocumentType, RetrievalFilters
from rag.retrieval.vector_store import QdrantVectorStore, VectorStore

DIMENSION = 4
COLLECTION = "test_chunks"


@pytest.fixture
def store() -> Iterator[QdrantVectorStore]:
    vector_store = QdrantVectorStore.in_memory(COLLECTION)
    vector_store.ensure_collection(DIMENSION)
    yield vector_store
    vector_store.close()


@pytest.fixture
def chunks(make_chunk: Callable[..., Chunk]) -> list[Chunk]:
    return [
        make_chunk("pump procedure", source_file="sop.md", doc_id="SOP-1"),
        make_chunk(
            "old pump procedure",
            source_file="sop-old.md",
            doc_id="SOP-1",
            status=DocumentStatus.SUPERSEDED,
        ),
        make_chunk(
            "compressor guide",
            source_file="tsg.md",
            doc_id="TSG-8",
            doc_type=DocumentType.TROUBLESHOOTING_GUIDE,
            asset_classes=("compressor",),
            site="SouthPlant",
        ),
        make_chunk(
            "alarm philosophy",
            source_file="aph.md",
            doc_id="APH-1",
            doc_type=DocumentType.ALARM_PHILOSOPHY,
            asset_classes=("general",),
            site="all",
            page=2,
            injection_findings=("instruction_override",),
        ),
        make_chunk("pump procedure part two", index=1, source_file="sop.md", doc_id="SOP-1"),
    ]


VECTORS = [
    [1.0, 0.0, 0.0, 0.0],
    [0.9, 0.1, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.7, 0.0, 0.0, 0.7],
]


def test_store_satisfies_the_vector_store_protocol(store: QdrantVectorStore) -> None:
    vector_store: VectorStore = store

    assert vector_store.count() == 0


def test_upsert_then_all_chunks_round_trips_every_field(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    store.upsert(chunks, VECTORS)

    stored = sorted(store.all_chunks(), key=lambda chunk: chunk.chunk_id)

    assert store.count() == len(chunks)
    assert stored == sorted(chunks, key=lambda chunk: chunk.chunk_id)


def test_upsert_overwrites_a_chunk_with_the_same_identifier(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    store.upsert(chunks[:1], VECTORS[:1])
    changed = chunks[0].model_copy(update={"text": "revised text"})

    store.upsert([changed], VECTORS[:1])

    assert store.all_chunks() == [changed]


def test_upsert_rejects_mismatched_chunks_and_vectors(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    with pytest.raises(ValueError, match="one vector per chunk"):
        store.upsert(chunks, VECTORS[:2])


def test_search_returns_nearest_chunks_first_with_cosine_scores(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    store.upsert(chunks, VECTORS)

    hits = store.search([1.0, 0.0, 0.0, 0.0], limit=3)

    assert [hit.chunk.source_file for hit in hits] == ["sop.md", "sop-old.md", "sop.md"]
    assert hits[0].score == pytest.approx(1.0)
    assert hits[1].score == pytest.approx(0.9 / (0.9**2 + 0.1**2) ** 0.5)
    assert hits[0].score > hits[1].score > hits[2].score


@pytest.mark.parametrize(
    "filters",
    [
        RetrievalFilters(),
        RetrievalFilters(doc_types=[DocumentType.TROUBLESHOOTING_GUIDE]),
        RetrievalFilters(
            doc_types=[DocumentType.OPERATING_PROCEDURE, DocumentType.ALARM_PHILOSOPHY]
        ),
        RetrievalFilters(asset_classes=["compressor"]),
        RetrievalFilters(asset_classes=["Pump"]),
        RetrievalFilters(sites=["SouthPlant"]),
        RetrievalFilters(sites=["NorthPlant"], include_superseded=False),
        RetrievalFilters(include_superseded=False),
        RetrievalFilters(asset_classes=["turbine"], sites=["EastRefinery"]),
        RetrievalFilters(doc_types=[], asset_classes=[], sites=[]),
    ],
)
def test_search_filter_agrees_with_the_filter_model(
    store: QdrantVectorStore, chunks: list[Chunk], filters: RetrievalFilters
) -> None:
    store.upsert(chunks, VECTORS)
    expected = {chunk.chunk_id for chunk in chunks if filters.matches(chunk.metadata)}

    hits = store.search([0.5, 0.5, 0.5, 0.5], limit=len(chunks), filters=filters)

    assert {hit.chunk.chunk_id for hit in hits} == expected


def test_asset_class_and_site_filters_keep_documents_that_apply_everywhere(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    store.upsert(chunks, VECTORS)
    filters = RetrievalFilters(asset_classes=["compressor"], sites=["SouthPlant"])

    hits = store.search([0.5, 0.5, 0.5, 0.5], limit=len(chunks), filters=filters)

    assert {hit.chunk.metadata.doc_id for hit in hits} == {"TSG-8", "APH-1"}


def test_delete_document_removes_only_its_chunks(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    store.upsert(chunks, VECTORS)

    store.delete_document("sop.md")

    assert sorted(chunk.source_file for chunk in store.all_chunks()) == [
        "aph.md",
        "sop-old.md",
        "tsg.md",
    ]


def test_ensure_collection_is_idempotent_and_keeps_data(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    store.upsert(chunks, VECTORS)

    store.ensure_collection(DIMENSION)

    assert store.count() == len(chunks)


def test_ensure_collection_rejects_a_different_dimension(store: QdrantVectorStore) -> None:
    with pytest.raises(VectorStoreError, match="rebuild"):
        store.ensure_collection(DIMENSION + 1)


def test_recreate_collection_empties_the_index_and_changes_dimension(
    store: QdrantVectorStore, chunks: list[Chunk]
) -> None:
    store.upsert(chunks, VECTORS)

    store.recreate_collection(DIMENSION + 1)

    assert store.count() == 0
    store.ensure_collection(DIMENSION + 1)


def test_recreate_collection_on_disk_leaves_no_old_points_behind(
    tmp_path: Path, chunks: list[Chunk]
) -> None:
    store = QdrantVectorStore.embedded(tmp_path / "index", COLLECTION)
    store.ensure_collection(DIMENSION)
    store.upsert(chunks, VECTORS)

    store.recreate_collection(DIMENSION + 1)
    empty_after_recreate = store.count()
    store.upsert(chunks[:1], [[1.0, 0.0, 0.0, 0.0, 0.0]])
    store.close()

    reopened = QdrantVectorStore.embedded(tmp_path / "index", COLLECTION)
    try:
        assert empty_after_recreate == 0
        assert reopened.all_chunks() == chunks[:1]
    finally:
        reopened.close()


def test_reads_on_a_missing_collection_return_nothing() -> None:
    store = QdrantVectorStore.in_memory("never_created")

    assert store.count() == 0
    assert store.all_chunks() == []
    assert store.search([1.0, 0.0, 0.0, 0.0], limit=3) == []


def test_all_chunks_pages_through_a_large_collection(
    store: QdrantVectorStore, make_chunk: Callable[..., Chunk]
) -> None:
    many = [make_chunk(f"chunk {index}", index=index) for index in range(300)]
    store.upsert(many, [[1.0, float(index), 0.0, 0.0] for index in range(300)])

    assert len(store.all_chunks()) == 300


def test_embedded_store_on_disk_persists_between_sessions(
    tmp_path: Path, chunks: list[Chunk]
) -> None:
    first = QdrantVectorStore.embedded(tmp_path / "index", COLLECTION)
    first.ensure_collection(DIMENSION)
    first.upsert(chunks, VECTORS)
    first.close()

    second = QdrantVectorStore.embedded(tmp_path / "index", COLLECTION)
    try:
        assert second.count() == len(chunks)
    finally:
        second.close()


def test_store_serves_concurrent_searches_from_worker_threads(
    tmp_path: Path, chunks: list[Chunk]
) -> None:
    store = QdrantVectorStore.embedded(tmp_path / "index", COLLECTION)
    store.ensure_collection(DIMENSION)
    store.upsert(chunks, VECTORS)

    def search(_: int) -> str:
        return store.search([1.0, 0.0, 0.0, 0.0], limit=1)[0].chunk.source_file

    try:
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(search, range(40)))
    finally:
        store.close()

    assert results == ["sop.md"] * 40


def test_reading_a_point_that_is_not_a_chunk_raises_vector_store_error() -> None:
    client = QdrantClient(location=":memory:")
    store = QdrantVectorStore(client, COLLECTION)
    store.ensure_collection(DIMENSION)
    client.upsert(
        COLLECTION,
        points=[models.PointStruct(id=1, vector=[1.0, 0.0, 0.0, 0.0], payload={"foreign": True})],
    )

    with pytest.raises(VectorStoreError, match="not a chunk"):
        store.all_chunks()
    with pytest.raises(VectorStoreError, match="not a chunk"):
        store.search([1.0, 0.0, 0.0, 0.0], limit=1)
    store.close()


def test_operations_after_close_raise_vector_store_error(chunks: list[Chunk]) -> None:
    store = QdrantVectorStore.in_memory(COLLECTION)
    store.ensure_collection(DIMENSION)
    store.close()

    with pytest.raises(VectorStoreError):
        store.upsert(chunks, VECTORS)
