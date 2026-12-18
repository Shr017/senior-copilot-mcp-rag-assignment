"""The synthesizer port and the citation rules every answer must satisfy."""

from dataclasses import dataclass
from typing import Protocol

from copilot.domain.answer import Answer, Statement
from copilot.domain.evidence import EvidenceBundle
from copilot.domain.plan import Plan


@dataclass(frozen=True, slots=True)
class SynthesisRequest:
    """Everything a synthesizer may use to write an answer."""

    message: str
    plan: Plan
    evidence: EvidenceBundle


class Synthesizer(Protocol):
    """Writes the structured answer for a request from its evidence."""

    async def synthesize(self, request: SynthesisRequest) -> Answer:
        """Return the answer. Every statement cites evidence identifiers."""
        ...


def enforce_citations(answer: Answer, evidence: EvidenceBundle) -> Answer:
    """Make an answer's citations truthful.

    A citation is kept only when it names evidence that exists in this run.
    Identifiers that were invented, mistyped, or that belong to quarantined
    passages are removed. A statement left with no citation is marked as
    unsupported, so the GUI can show it as such instead of presenting it with
    the same authority as a grounded one.
    """
    valid = evidence.identifiers()

    def check(statement: Statement) -> Statement:
        kept: list[str] = []
        for citation in statement.citations:
            identifier = citation.strip().strip("[]")
            if identifier in valid and identifier not in kept:
                kept.append(identifier)
        return statement.model_copy(update={"citations": kept, "supported": bool(kept)})

    return answer.model_copy(
        update={
            "summary": check(answer.summary),
            "findings": [check(item) for item in answer.findings],
            "contributing_factors": [check(item) for item in answer.contributing_factors],
            "recommended_actions": [check(item) for item in answer.recommended_actions],
            "evidence_influence": [check(item) for item in answer.evidence_influence],
            "conflicts": [check(item) for item in answer.conflicts],
        }
    )


def count_unsupported(answer: Answer) -> int:
    """Return how many statements of the answer have no valid citation."""
    return sum(1 for statement in answer.statements() if not statement.supported)
