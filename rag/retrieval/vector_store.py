"""Vector index: the port and its Qdrant implementation.

``VectorStore`` is what ingestion and retrieval depend on. ``QdrantVectorStore``
implements it on the Qdrant client, which runs either embedded in the process
(in memory or in a directory) or against a Qdrant server. The chunk is stored
whole as the point payload, so the index is the single source of truth for
both dense and lexical search.
"""

import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol

from pydantic import ValidationError
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ApiException

from rag.errors import VectorStoreError
from rag.models import Chunk, DocumentStatus, RetrievalFilters
from rag.settings import IN_MEMORY_LOCATION

SCROLL_PAGE_SIZE: Final = 256

_SOURCE_FILE_KEY: Final = "source_file"
_DOC_TYPE_KEY: Final = "metadata.doc_type"
_ASSET_CLASSES_KEY: Final = "metadata.asset_classes"
_SITE_KEY: Final = "metadata.site"
_STATUS_KEY: Final = "metadata.status"

# The embedded client reports misuse with ValueError and RuntimeError, the
# remote client with ApiException, and a storage directory problem is OSError.
_CLIENT_ERRORS: Final = (ApiException, ValueError, RuntimeError, OSError)


@dataclass(frozen=True, slots=True)
class ScoredChunk:
    """A chunk found by dense search and its cosine similarity to the query."""

    chunk: Chunk
    score: float


class VectorStore(Protocol):
    """A collection of chunks searchable by vector similarity."""

    def ensure_collection(self, dimension: int) -> None:
        """Create the collection if it is absent; reject a different vector size."""
        ...

    def recreate_collection(self, dimension: int) -> None:
        """Drop the collection with everything in it and create it empty."""
        ...

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        """Insert chunks with their vectors, replacing chunks with the same identifier."""
        ...

    def delete_document(self, source_file: str) -> None:
        """Remove every chunk of the document stored under ``source_file``."""
        ...

    def search(
        self,
        vector: Sequence[float],
        limit: int,
        filters: RetrievalFilters | None = None,
    ) -> list[ScoredChunk]:
        """Return the ``limit`` chunks most similar to ``vector`` that pass ``filters``."""
        ...

    def all_chunks(self) -> list[Chunk]:
        """Return every chunk in the collection."""
        ...

    def count(self) -> int:
        """Return the number of chunks in the collection."""
        ...

    def close(self) -> None:
        """Release the connection or the storage directory."""
        ...


class QdrantVectorStore:
    """``VectorStore`` on Qdrant with cosine distance.

    The embedded client is not safe for concurrent use and the retrieval
    service is called from worker threads, so every client call is made under
    one lock. Reads on a collection that does not exist yet return nothing,
    which lets the service start before the first ingestion.
    """

    def __init__(self, client: QdrantClient, collection: str) -> None:
        self._client = client
        self._collection = collection
        self._lock = threading.RLock()
        self._known_to_exist = False

    @classmethod
    def in_memory(cls, collection: str) -> "QdrantVectorStore":
        """Return a store that lives in process memory and is lost on close."""
        return cls(QdrantClient(location=IN_MEMORY_LOCATION), collection)

    @classmethod
    def embedded(cls, path: Path, collection: str) -> "QdrantVectorStore":
        """Return a store kept in the directory ``path``.

        The directory can be open in one process at a time. SQLite's check
        that a connection stays on its creating thread is disabled because
        the store serialises all access itself.
        """
        try:
            client = QdrantClient(path=str(path), force_disable_check_same_thread=True)
        except _CLIENT_ERRORS as error:
            raise VectorStoreError(f"cannot open vector store at {path}: {error}") from error
        return cls(client, collection)

    @classmethod
    def server(cls, url: str, collection: str) -> "QdrantVectorStore":
        """Return a store backed by the Qdrant server at ``url``."""
        return cls(QdrantClient(url=url), collection)

    def ensure_collection(self, dimension: int) -> None:
        """Create the collection if it is absent.

        Raises:
            VectorStoreError: If the collection exists with another vector
                size, which means it was built with a different embedder.
        """
        with self._client_call("ensure collection") as client:
            if not client.collection_exists(self._collection):
                self._create(client, dimension)
                return
            stored = client.get_collection(self._collection).config.params.vectors
        stored_size = stored.size if isinstance(stored, models.VectorParams) else None
        if stored_size != dimension:
            raise VectorStoreError(
                f"collection {self._collection} holds vectors of size {stored_size} but the "
                f"embedder produces size {dimension}; run the ingestion with --rebuild"
            )
        self._known_to_exist = True

    def recreate_collection(self, dimension: int) -> None:
        """Drop the collection with everything in it and create it empty.

        The points are deleted before the collection is dropped. The embedded
        client cannot remove its storage file while it holds it open, which
        on Windows leaves the file in place, and the old points would then
        reappear in the new collection. Emptying the collection first leaves
        nothing behind in either case.
        """
        everything = models.FilterSelector(filter=models.Filter())
        with self._client_call("recreate collection") as client:
            if client.collection_exists(self._collection):
                client.delete(self._collection, points_selector=everything, wait=True)
                client.delete_collection(self._collection)
            self._create(client, dimension)

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        """Insert chunks with their vectors, replacing chunks with the same identifier.

        All points go in one request, so the chunks of a document are written
        together or not at all.

        Raises:
            ValueError: If the number of vectors differs from the number of chunks.
        """
        if len(chunks) != len(vectors):
            raise ValueError("upsert needs exactly one vector per chunk")
        points = [
            models.PointStruct(
                id=chunk.chunk_id,
                vector=list(vector),
                payload=chunk.model_dump(mode="json"),
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        with self._client_call("upsert") as client:
            client.upsert(self._collection, points=points, wait=True)

    def delete_document(self, source_file: str) -> None:
        """Remove every chunk of the document stored under ``source_file``."""
        selector = models.FilterSelector(
            filter=models.Filter(must=[_match_any(_SOURCE_FILE_KEY, [source_file])])
        )
        with self._client_call("delete document") as client:
            client.delete(self._collection, points_selector=selector, wait=True)

    def search(
        self,
        vector: Sequence[float],
        limit: int,
        filters: RetrievalFilters | None = None,
    ) -> list[ScoredChunk]:
        """Return the ``limit`` chunks most similar to ``vector`` that pass ``filters``."""
        with self._client_call("search") as client:
            if not self._exists(client):
                return []
            response = client.query_points(
                self._collection,
                query=list(vector),
                query_filter=_to_qdrant_filter(filters),
                limit=limit,
                with_payload=True,
            )
        return [
            ScoredChunk(chunk=self._to_chunk(point.payload), score=point.score)
            for point in response.points
        ]

    def all_chunks(self) -> list[Chunk]:
        """Return every chunk in the collection, in identifier order."""
        chunks: list[Chunk] = []
        with self._client_call("scroll") as client:
            if not self._exists(client):
                return chunks
            offset: models.ExtendedPointId | None = None
            while True:
                records, offset = client.scroll(
                    self._collection,
                    limit=SCROLL_PAGE_SIZE,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
                chunks.extend(self._to_chunk(record.payload) for record in records)
                if offset is None:
                    return chunks

    def count(self) -> int:
        """Return the number of chunks in the collection."""
        with self._client_call("count") as client:
            if not self._exists(client):
                return 0
            return client.count(self._collection, exact=True).count

    def close(self) -> None:
        """Release the connection or the storage directory."""
        with self._client_call("close") as client:
            client.close()

    @contextmanager
    def _client_call(self, operation: str) -> Iterator[QdrantClient]:
        """Give exclusive use of the client and translate its errors."""
        with self._lock:
            try:
                yield self._client
            except _CLIENT_ERRORS as error:
                raise VectorStoreError(f"vector store {operation} failed: {error}") from error

    def _to_chunk(self, payload: Mapping[str, Any] | None) -> Chunk:
        try:
            return Chunk.model_validate(payload)
        except ValidationError as error:
            raise VectorStoreError(
                f"collection {self._collection} holds a point that is not a chunk of this "
                "package; use another collection name or run the ingestion with --rebuild"
            ) from error

    def _create(self, client: QdrantClient, dimension: int) -> None:
        client.create_collection(
            self._collection,
            vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE),
        )
        self._known_to_exist = True

    def _exists(self, client: QdrantClient) -> bool:
        if not self._known_to_exist:
            self._known_to_exist = client.collection_exists(self._collection)
        return self._known_to_exist


def _match_any(key: str, values: Sequence[str]) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchAny(any=list(values)))


def _to_qdrant_filter(filters: RetrievalFilters | None) -> models.Filter | None:
    """Translate the filter model into a Qdrant filter with the same meaning.

    ``RetrievalFilters.matches`` is the reference. The lexical search applies
    that method directly, and a test checks that both agree.
    """
    if filters is None:
        return None
    must: list[models.Condition] = []
    if filters.doc_types:
        must.append(_match_any(_DOC_TYPE_KEY, [doc_type.value for doc_type in filters.doc_types]))
    if filters.asset_classes:
        must.append(_match_any(_ASSET_CLASSES_KEY, filters.applicable_asset_classes()))
    if filters.sites:
        must.append(_match_any(_SITE_KEY, filters.applicable_sites()))
    must_not: list[models.Condition] = []
    if not filters.include_superseded:
        must_not.append(_match_any(_STATUS_KEY, [DocumentStatus.SUPERSEDED.value]))
    if not must and not must_not:
        return None
    return models.Filter(must=must, must_not=must_not)
