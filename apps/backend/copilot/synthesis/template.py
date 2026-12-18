"""The template synthesizer: a grounded answer without a language model.

It states what the tool evidence says, quotes the relevant sentences of the
retrieved documents, and explains which alarm data made each document
relevant. Nothing is invented: every sentence is either derived from a tool
result by a fixed rule or quoted from a document, and each cites its source.

It serves three purposes. It is the synthesizer in offline mode. It is the
fallback when the language model fails. And it makes the end-to-end tests
deterministic.
"""

from copilot.domain.answer import Answer, Confidence, Draft, Statement
from copilot.domain.evidence import DocumentEvidence, EvidenceBundle
from copilot.evidence.reconciler import SUPERSEDED
from copilot.synthesis.base import SynthesisRequest, enforce_citations
from copilot.synthesis.documents import matched_terms, select_excerpt
from copilot.synthesis.facts import Facts, describe

ESCALATION_INTENT = "prioritize_and_escalate"
_MAX_DOCUMENT_STATEMENTS = 4
_MAX_SUMMARY_PARTS = 3
_MAX_INFLUENCE_TERMS = 3
_USABLE_RETRIEVAL = ("high", "medium")


class TemplateSynthesizer:
    """Composes the answer from fixed rules over the evidence."""

    async def synthesize(self, request: SynthesisRequest) -> Answer:
        """Return the answer for ``request``."""
        evidence = request.evidence
        facts = describe(evidence.tools)
        documents = [doc for doc in evidence.documents if doc.status != SUPERSEDED]
        terms = [*facts.focus_terms, request.message]

        document_actions: list[Statement] = []
        influence: list[Statement] = []
        for document in documents[:_MAX_DOCUMENT_STATEMENTS]:
            document_actions.append(_quote(document, terms))
            influence.append(_explain_relevance(document, facts))

        confidence, reason = _confidence(evidence, bool(documents))
        answer = Answer(
            summary=_summarise(facts, documents, evidence),
            findings=facts.findings,
            contributing_factors=facts.factors,
            recommended_actions=[*document_actions, *facts.actions],
            evidence_influence=influence,
            conflicts=[
                Statement(text=conflict.description, citations=conflict.evidence_ids)
                for conflict in evidence.conflicts
            ],
            gaps=list(evidence.gaps),
            confidence=confidence,
            confidence_reason=reason,
            drafts=list(facts.drafts),
            synthesizer="template",
        )
        if request.plan.intent == ESCALATION_INTENT:
            answer.drafts.append(_escalation_summary(answer))
        return enforce_citations(answer, evidence)


def _quote(document: DocumentEvidence, terms: list[str]) -> Statement:
    """State what a document prescribes, in its own words."""
    excerpt = select_excerpt(document.text, terms)
    section = document.section_path[-1] if document.section_path else document.title
    return Statement(
        text=f"{document.doc_id} rev {document.revision}, {section}: {excerpt}",
        citations=[document.id],
    )


def _explain_relevance(document: DocumentEvidence, facts: Facts) -> Statement:
    """Say which tool evidence made a document relevant.

    A passage is linked to tool evidence through shared terms: an alarm name
    or an asset reported by a tool that also occurs in the passage.
    """
    searchable = " ".join([document.title, *document.section_path, document.text])
    shared = matched_terms(searchable, list(facts.focus_terms))[:_MAX_INFLUENCE_TERMS]
    if not shared:
        return Statement(
            text=f"{document.citation} was retrieved as general guidance for this request.",
            citations=[document.id],
        )
    sources: list[str] = []
    for term in shared:
        source = facts.focus_terms[term]
        if source not in sources:
            sources.append(source)
    return Statement(
        text=(
            f"{document.citation} was retrieved because the tool results point to "
            f"{', '.join(shared)}. Its guidance is the basis of the recommended action that "
            "cites it."
        ),
        citations=[document.id, *sources],
    )


def _summarise(
    facts: Facts, documents: list[DocumentEvidence], evidence: EvidenceBundle
) -> Statement:
    """Open the answer with the most important statements, cited."""
    parts = [*facts.findings[:2], *facts.factors[:1]][:_MAX_SUMMARY_PARTS]
    if not parts and not documents:
        return Statement(
            text="No evidence could be gathered for this request. See the gaps below.",
            citations=[],
            supported=False,
        )
    text = " ".join(part.text for part in parts)
    citations = [citation for part in parts for citation in part.citations]
    if documents:
        titles = sorted({f"{doc.doc_id} rev {doc.revision}" for doc in documents})
        text = f"{text} Applicable guidance: {', '.join(titles)}.".strip()
        citations.extend(doc.id for doc in documents)
    if evidence.gaps:
        text += " Some sources could not be used; see the gaps."
    return Statement(text=text, citations=list(dict.fromkeys(citations)))


def _confidence(evidence: EvidenceBundle, has_documents: bool) -> tuple[Confidence, str]:
    """Rate the answer by how much of the intended evidence is present."""
    if not evidence.tools and not has_documents:
        return "low", "Neither tool results nor documents were obtained."
    reasons: list[str] = []
    if not evidence.tools:
        reasons.append("no tool result was obtained")
    if evidence.retrieval_confidence is not None and (
        not has_documents or evidence.retrieval_confidence not in _USABLE_RETRIEVAL
    ):
        reasons.append(f"document retrieval confidence is {evidence.retrieval_confidence}")
    if evidence.gaps:
        reasons.append(f"{len(evidence.gaps)} source(s) or step(s) did not contribute")
    if evidence.conflicts:
        reasons.append("the documents contain a superseded revision")
    if not reasons:
        return "high", "Tool results and current documents are both present and agree."
    level: Confidence = "low" if not evidence.tools else "medium"
    return level, "; ".join(reasons).capitalize() + "."


def _escalation_summary(answer: Answer) -> Draft:
    """Lay out the answer as an escalation summary a supervisor can act on."""

    def bullets(statements: list[Statement]) -> str:
        if not statements:
            return "- None recorded."
        return "\n".join(
            f"- {item.text} [{', '.join(item.citations)}]" if item.citations else f"- {item.text}"
            for item in statements
        )

    body = "\n\n".join(
        [
            "## Situation",
            bullets(answer.findings),
            "## Contributing factors and history",
            bullets(answer.contributing_factors),
            "## Requested actions",
            bullets(answer.recommended_actions),
            "## Open points",
            "\n".join(f"- {gap}" for gap in answer.gaps) or "- None.",
        ]
    )
    return Draft(kind="escalation_summary", title="Escalation summary", body=body)
