"""Confidence: decide how well the corpus supports a query.

Two independent signals are used. The best dense similarity says whether any
passage is about the same thing as the query. The lexical coverage says what
share of the query's terms the best matching passage actually contains. A
query the corpus answers scores well on both; a query about something else
scores badly on both; anything in between is reported as such, so that the
caller can say how far the documents support the answer.
"""

from dataclasses import dataclass

from rag.models import ConfidenceLevel
from rag.settings import ConfidenceThresholds


@dataclass(frozen=True, slots=True)
class ConfidenceAssessment:
    """A confidence level and the sentence that explains it."""

    level: ConfidenceLevel
    reason: str


def assess_confidence(
    top_dense_score: float | None,
    lexical_coverage: float,
    thresholds: ConfidenceThresholds,
) -> ConfidenceAssessment:
    """Map the two retrieval signals to a confidence level.

    Each signal is weak (below its floor), acceptable, or strong. The level is:

    - ``none`` when both signals are weak,
    - ``low`` when exactly one is weak,
    - ``high`` when both are strong,
    - ``medium`` otherwise.

    ``top_dense_score`` is None when dense search returned nothing.
    """
    dense = 0.0 if top_dense_score is None else top_dense_score
    dense_weak = top_dense_score is None or dense < thresholds.dense_floor
    coverage_weak = lexical_coverage < thresholds.coverage_floor
    observed = (
        f"best dense similarity {dense:.2f} (minimum {thresholds.dense_floor:.2f}, strong "
        f"{thresholds.dense_strong:.2f}), {lexical_coverage:.0%} of the query terms in the best "
        f"passage (minimum {thresholds.coverage_floor:.0%}, strong "
        f"{thresholds.coverage_strong:.0%})"
    )
    if dense_weak and coverage_weak:
        return ConfidenceAssessment(
            ConfidenceLevel.NONE, f"No passage supports the query: {observed}."
        )
    if dense_weak or coverage_weak:
        weak_signal = "dense similarity" if dense_weak else "term coverage"
        return ConfidenceAssessment(
            ConfidenceLevel.LOW,
            f"Weak support, the {weak_signal} is below its minimum: {observed}.",
        )
    if dense >= thresholds.dense_strong and lexical_coverage >= thresholds.coverage_strong:
        return ConfidenceAssessment(ConfidenceLevel.HIGH, f"Strong support: {observed}.")
    return ConfidenceAssessment(ConfidenceLevel.MEDIUM, f"Partial support: {observed}.")
