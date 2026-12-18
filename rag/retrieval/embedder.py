"""Embedders: turn text into vectors for dense search.

``Embedder`` is the port. ``FastEmbedEmbedder`` runs a sentence embedding
model locally through ONNX and is what the copilot uses. ``HashingEmbedder``
needs no model file and gives the same vector for the same text on every
machine, which is what tests and offline demonstrations need.
"""

import hashlib
import itertools
import math
import threading
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Final, Protocol

from rag.errors import EmbeddingError
from rag.retrieval.tokenizer import tokenize
from rag.settings import DEFAULT_EMBEDDING_MODEL

DEFAULT_HASHING_DIMENSION: Final = 2048
WORD_WEIGHT: Final = 1.0
WORD_PAIR_WEIGHT: Final = 0.5
CHARACTER_GRAM_WEIGHT: Final = 0.2
CHARACTER_GRAM_SIZES: Final = (3, 4)
_HASH_BYTES: Final = 8
_SIGN_BIT: Final = 1 << (8 * _HASH_BYTES - 1)


class Embedder(Protocol):
    """Maps text to vectors in one embedding space.

    ``name`` identifies the space. Vectors from embedders with different
    names must never be compared, so the name is stored with every chunk and
    ingestion re-indexes a document whose chunks carry another name.
    """

    @property
    def name(self) -> str:
        """Return the identifier of the embedding space."""
        ...

    @property
    def dimension(self) -> int:
        """Return the length of the vectors."""
        ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector per text, in order."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Return the vector of a search query."""
        ...


class HashingEmbedder:
    """Feature hashing of words, word pairs and character n-grams.

    Each feature is hashed to one position of the vector and to a sign, the
    weights are summed and the vector is scaled to unit length (Weinberger et
    al., "Feature Hashing for Large Scale Multitask Learning", 2009). Words
    carry most of the weight. Word pairs reward phrases, and character n-grams
    give partial credit to variants of a word such as "surge" and "surging".

    The vectors capture shared vocabulary, not meaning. That is enough for a
    deterministic test double and for running without a model download.
    """

    def __init__(self, dimension: int = DEFAULT_HASHING_DIMENSION) -> None:
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        self._dimension = dimension

    @property
    def name(self) -> str:
        """Return the identifier of the embedding space, which includes the size."""
        return f"hashing-{self._dimension}"

    @property
    def dimension(self) -> int:
        """Return the length of the vectors."""
        return self._dimension

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one unit vector per text, in order."""
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        """Return the unit vector of a query; queries and documents are treated alike."""
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        for feature, weight in _features(tokenize(text)):
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=_HASH_BYTES).digest()
            value = int.from_bytes(digest, "big")
            sign = 1.0 if value & _SIGN_BIT else -1.0
            vector[value % self._dimension] += sign * weight
        norm = math.sqrt(sum(component * component for component in vector))
        if norm == 0.0:
            return vector
        return [component / norm for component in vector]


def _features(terms: Sequence[str]) -> Iterator[tuple[str, float]]:
    """Yield the weighted features of a token sequence.

    Feature names carry a prefix so that the word "pump" and the character
    gram "pump" hash to different positions.
    """
    for term in terms:
        yield f"word:{term}", WORD_WEIGHT
        padded = f"<{term}>"
        for size in CHARACTER_GRAM_SIZES:
            for start in range(len(padded) - size + 1):
                yield f"gram:{padded[start : start + size]}", CHARACTER_GRAM_WEIGHT
    for first, second in itertools.pairwise(terms):
        yield f"pair:{first} {second}", WORD_PAIR_WEIGHT


class FastEmbedEmbedder:
    """A sentence embedding model run locally through ONNX by ``fastembed``.

    The model file is downloaded to ``cache_dir`` on first use and loaded from
    there afterwards, so only the first start needs network access.

    Calls are serialised with a lock. Embedding one query takes a few
    milliseconds, and the lock removes any dependence on the thread safety of
    the tokenizer and of the inference session.
    """

    def __init__(
        self,
        model_name: str = DEFAULT_EMBEDDING_MODEL,
        cache_dir: Path | None = None,
    ) -> None:
        # Imported here because loading the ONNX runtime takes seconds and a
        # process that uses the hashing embedder should not pay for it.
        from fastembed import TextEmbedding

        self._model_name = model_name
        self._lock = threading.Lock()
        try:
            self._model = TextEmbedding(
                model_name=model_name,
                cache_dir=None if cache_dir is None else str(cache_dir),
            )
            self._dimension = int(self._model.embedding_size)
        except (ValueError, OSError) as error:
            raise EmbeddingError(f"cannot load embedding model {model_name}: {error}") from error

    @property
    def name(self) -> str:
        """Return the model name, which identifies the embedding space."""
        return self._model_name

    @property
    def dimension(self) -> int:
        """Return the length of the vectors the model produces."""
        return self._dimension

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector per text, in order."""
        with self._lock:
            vectors = list(self._model.embed(list(texts)))
        return [[float(value) for value in vector] for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        """Return the vector of a search query."""
        with self._lock:
            (vector,) = self._model.query_embed(text)
        return [float(value) for value in vector]
