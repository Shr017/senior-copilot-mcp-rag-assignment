"""Configuration of the document retrieval package, read from the environment.

Field names are the environment variable names in lower case, so
``VECTOR_STORE_URL`` sets ``vector_store_url``. An empty variable is treated as
unset.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Final, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGED_DOCUMENTS: Final = Path(__file__).resolve().parent / "documents"
DEFAULT_EMBEDDING_MODEL: Final = "BAAI/bge-small-en-v1.5"
IN_MEMORY_LOCATION: Final = ":memory:"


class EmbeddingProvider(StrEnum):
    """The available implementations of the embedder."""

    FASTEMBED = "fastembed"
    HASHING = "hashing"


@dataclass(frozen=True, slots=True)
class DenseThresholds:
    """Cosine similarity levels that separate weak, usable and strong matches."""

    floor: float
    strong: float


@dataclass(frozen=True, slots=True)
class ConfidenceThresholds:
    """The four levels the confidence assessment compares its signals with."""

    dense_floor: float
    dense_strong: float
    coverage_floor: float
    coverage_strong: float


# Similarity scores are not comparable between embedding spaces, so each
# provider has its own levels, calibrated on the packaged corpus. With
# bge-small-en-v1.5 unrelated questions peaked at 0.59 and questions the corpus
# answers started at 0.70; with the hashing embedder the two groups were at
# 0.14 and 0.26. Each floor sits in the gap between the groups. The strong
# level is the score that questions answered directly by a passage reach.
DENSE_THRESHOLDS: Final[Mapping[EmbeddingProvider, DenseThresholds]] = MappingProxyType(
    {
        EmbeddingProvider.FASTEMBED: DenseThresholds(floor=0.64, strong=0.72),
        EmbeddingProvider.HASHING: DenseThresholds(floor=0.20, strong=0.35),
    }
)

# A passage supports a query lexically when it contains two thirds of the
# query's terms, and strongly when it contains four fifths. The floor is just
# under two thirds so that two terms out of three pass.
DEFAULT_MIN_LEXICAL_COVERAGE: Final = 0.66
DEFAULT_STRONG_LEXICAL_COVERAGE: Final = 0.8


class RagSettings(BaseSettings):
    """Typed settings for ingestion and retrieval.

    ``vector_store_url`` selects a Qdrant server. Without it the index is
    embedded in the process and stored under ``vector_store_path``, or held in
    memory when the path is ``:memory:``. The dense score settings default to
    the calibrated levels of the chosen embedding provider.
    """

    model_config = SettingsConfigDict(env_ignore_empty=True, extra="ignore")

    document_path: Path = PACKAGED_DOCUMENTS
    vector_store_url: str | None = None
    vector_store_path: str = "data/qdrant"
    vector_collection: str = Field(default="plant_documents", min_length=1)
    embedding_provider: EmbeddingProvider = EmbeddingProvider.FASTEMBED
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    embedding_cache_path: Path = Path("data/models")
    rag_top_k: int = Field(default=6, ge=1, le=50)
    rag_chunk_size: int = Field(default=1200, ge=200)
    rag_chunk_overlap: int = Field(default=200, ge=0)
    rag_min_dense_score: float | None = Field(default=None, ge=-1.0, le=1.0)
    rag_strong_dense_score: float | None = Field(default=None, ge=-1.0, le=1.0)
    rag_min_lexical_coverage: float = Field(default=DEFAULT_MIN_LEXICAL_COVERAGE, ge=0.0, le=1.0)
    rag_strong_lexical_coverage: float = Field(
        default=DEFAULT_STRONG_LEXICAL_COVERAGE, ge=0.0, le=1.0
    )
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.rag_chunk_overlap >= self.rag_chunk_size:
            raise ValueError("RAG_CHUNK_OVERLAP must be smaller than RAG_CHUNK_SIZE")
        if self.rag_strong_lexical_coverage < self.rag_min_lexical_coverage:
            raise ValueError(
                "RAG_STRONG_LEXICAL_COVERAGE must not be below RAG_MIN_LEXICAL_COVERAGE"
            )
        thresholds = self.confidence_thresholds()
        if thresholds.dense_strong < thresholds.dense_floor:
            raise ValueError("RAG_STRONG_DENSE_SCORE must not be below RAG_MIN_DENSE_SCORE")
        return self

    def confidence_thresholds(self) -> ConfidenceThresholds:
        """Return the confidence levels for the configured embedding provider."""
        calibrated = DENSE_THRESHOLDS[self.embedding_provider]
        floor = calibrated.floor if self.rag_min_dense_score is None else self.rag_min_dense_score
        strong = (
            calibrated.strong
            if self.rag_strong_dense_score is None
            else self.rag_strong_dense_score
        )
        return ConfidenceThresholds(
            dense_floor=floor,
            dense_strong=strong,
            coverage_floor=self.rag_min_lexical_coverage,
            coverage_strong=self.rag_strong_lexical_coverage,
        )
