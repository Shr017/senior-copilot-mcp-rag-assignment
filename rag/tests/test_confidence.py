"""Tests for the mapping from retrieval signals to a confidence level."""

import pytest

from rag.models import ConfidenceLevel
from rag.retrieval.confidence import assess_confidence
from rag.settings import ConfidenceThresholds, EmbeddingProvider, RagSettings

THRESHOLDS = ConfidenceThresholds(
    dense_floor=0.2, dense_strong=0.4, coverage_floor=0.5, coverage_strong=0.8
)


@pytest.mark.parametrize(
    ("dense", "coverage", "expected"),
    [
        (0.45, 1.0, ConfidenceLevel.HIGH),
        (0.40, 0.8, ConfidenceLevel.HIGH),
        (0.45, 0.6, ConfidenceLevel.MEDIUM),
        (0.30, 1.0, ConfidenceLevel.MEDIUM),
        (0.20, 0.5, ConfidenceLevel.MEDIUM),
        (0.45, 0.2, ConfidenceLevel.LOW),
        (0.10, 1.0, ConfidenceLevel.LOW),
        (0.30, 0.0, ConfidenceLevel.LOW),
        (0.19, 0.49, ConfidenceLevel.NONE),
        (0.0, 0.0, ConfidenceLevel.NONE),
        (None, 0.0, ConfidenceLevel.NONE),
        (None, 1.0, ConfidenceLevel.LOW),
    ],
)
def test_assess_confidence_levels(
    dense: float | None, coverage: float, expected: ConfidenceLevel
) -> None:
    assert assess_confidence(dense, coverage, THRESHOLDS).level is expected


def test_assess_confidence_explains_itself_with_the_observed_values() -> None:
    assessment = assess_confidence(0.45, 0.6, THRESHOLDS)

    assert "0.45" in assessment.reason
    assert "60%" in assessment.reason


def test_assess_confidence_reason_for_none_says_nothing_was_found() -> None:
    assessment = assess_confidence(None, 0.0, THRESHOLDS)

    assert assessment.reason.startswith("No passage")


def test_settings_hold_separate_dense_thresholds_per_embedding_provider() -> None:
    fastembed = RagSettings(embedding_provider=EmbeddingProvider.FASTEMBED).confidence_thresholds()
    hashing = RagSettings(embedding_provider=EmbeddingProvider.HASHING).confidence_thresholds()

    assert fastembed.dense_floor > hashing.dense_floor
    assert fastembed.dense_strong > hashing.dense_strong
    assert fastembed.coverage_floor == hashing.coverage_floor


def test_settings_let_the_environment_override_the_thresholds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hashing")
    monkeypatch.setenv("RAG_MIN_DENSE_SCORE", "0.01")
    monkeypatch.setenv("RAG_STRONG_DENSE_SCORE", "0.02")
    monkeypatch.setenv("RAG_MIN_LEXICAL_COVERAGE", "0.3")

    thresholds = RagSettings().confidence_thresholds()

    assert thresholds.dense_floor == 0.01
    assert thresholds.dense_strong == 0.02
    assert thresholds.coverage_floor == 0.3


def test_settings_reject_a_strong_level_below_the_floor() -> None:
    with pytest.raises(ValueError, match="RAG_STRONG_DENSE_SCORE"):
        RagSettings(rag_min_dense_score=0.9, rag_strong_dense_score=0.5)
