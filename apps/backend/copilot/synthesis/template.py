"""The template synthesizer: a grounded answer without a language model.

It states what the tool evidence says, quotes the relevant sentences of the
retrieved documents, and explains which alarm data made each document
relevant. Nothing is invented: every sentence is either derived from a tool
result by a fixed rule or quoted from a document, and each cites its source.

It serves three purposes. It is the synthesizer in offline mode. It is the
fallback when the language model fails. And it makes the end-to-end tests
deterministic.
"""

import re

from copilot.domain.answer import Answer, Confidence, Draft, Statement
from copilot.domain.evidence import SUPERSEDED, DocumentEvidence, EvidenceBundle
from copilot.synthesis.base import SynthesisRequest, enforce_citations
from copilot.synthesis.documents import matched_terms, select_excerpt
from copilot.synthesis.facts import Facts, describe

ESCALATION_INTENT = "prioritize_and_escalate"
_MAX_DOCUMENT_STATEMENTS = 4
_MAX_PASSAGES_PER_DOCUMENT = 2
_MAX_SUMMARY_PARTS = 3
_MAX_INFLUENCE_TERMS = 3
_USABLE_RETRIEVAL = ("high", "medium")
_NORMATIVE_TYPES = frozenset(
    {
        "operating_procedure",
        "escalation_procedure",
        "safety_instruction",
        "operator_guideline",
        "alarm_philosophy",
        "engineering_standard",
    }
)
_REFERENCE_SECTION = re.compile(
    r"\b(references|related documents|revision history|records)\b", re.IGNORECASE
)


class TemplateSynthesizer:
    """Composes the answer from fixed rules over the evidence."""

    async def synthesize(self, request: SynthesisRequest) -> Answer:
        """Return the answer for ``request``."""
        evidence = request.evidence
        if evidence.awaiting_approval and not evidence.tools and not evidence.documents:
            return _pending_writes(evidence)
        facts = describe(evidence.tools)
        documents = [doc for doc in evidence.documents if doc.status != SUPERSEDED]
        terms = [*facts.focus_terms, *facts.asset_terms, request.message]

        document_actions: list[Statement] = []
        influence: list[Statement] = []
        for document in _spread_over_documents(documents):
            document_actions.append(_quote(document, terms))
            influence.append(_explain_relevance(document, facts))

        expects_tools = any(step.kind == "tool" for step in request.plan.steps)
        confidence, reason = _confidence(evidence, bool(documents), expects_tools)
        answer = Answer(
            summary=_summarise(facts, documents, document_actions, evidence),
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


def _spread_over_documents(documents: list[DocumentEvidence]) -> list[DocumentEvidence]:
    """Choose the passages to quote as guidance.

    Documents that prescribe what to do, such as procedures and standards, are
    quoted before documents that describe or explain, such as troubleshooting
    guides and ticket notes; within each group the retrieval order is kept.
    No single document may crowd out the rest.
    """
    eligible = [
        document
        for document in documents
        # A list of references or a revision table is evidence that the
        # document exists, not guidance worth quoting.
        if not _REFERENCE_SECTION.search(document.section_path[-1] if document.section_path else "")
    ]
    by_authority = sorted(eligible, key=lambda document: document.doc_type not in _NORMATIVE_TYPES)
    chosen: list[DocumentEvidence] = []
    per_document: dict[str, int] = {}
    for document in by_authority:
        if per_document.get(document.doc_id, 0) < _MAX_PASSAGES_PER_DOCUMENT:
            chosen.append(document)
            per_document[document.doc_id] = per_document.get(document.doc_id, 0) + 1
        if len(chosen) == _MAX_DOCUMENT_STATEMENTS:
            break
    return chosen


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
    sources_by_term = {**facts.asset_terms, **facts.focus_terms}
    # Alarm names say more about why a passage matters than the asset's name
    # does, so they are listed first.
    shared = [
        *matched_terms(searchable, list(facts.focus_terms)),
        *matched_terms(searchable, list(facts.asset_terms)),
    ][:_MAX_INFLUENCE_TERMS]
    if not shared:
        return Statement(
            text=f"{document.citation} was retrieved as general guidance for this request.",
            citations=[document.id],
        )
    sources: list[str] = []
    for term in shared:
        source = sources_by_term[term]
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
    facts: Facts,
    documents: list[DocumentEvidence],
    quotes: list[Statement],
    evidence: EvidenceBundle,
) -> Statement:
    """Open the answer with the most important statements, cited.

    A request answered from documents alone has no tool finding to lead with,
    so its summary is the best matching passage.
    """
    leading = facts.headlines or facts.findings
    parts = [*leading[:2], *facts.factors[:1]][:_MAX_SUMMARY_PARTS]
    if not parts and quotes:
        return quotes[0].model_copy()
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


def _pending_writes(evidence: EvidenceBundle) -> Answer:
    """Answer a run that looked nothing up and only prepared writes.

    The summary describes the state of the run, not the plant, so it needs no
    citation and is not marked as unsupported.
    """
    subjects = evidence.awaiting_approval
    if len(subjects) == 1:
        text = (
            f"{subjects[0]} is prepared and waits for your approval. "
            "Nothing is written until you approve."
        )
    else:
        text = (
            f"{len(subjects)} writes are prepared and wait for your approval: "
            f"{', '.join(subjects)}. Nothing is written until you approve."
        )
    return Answer(
        summary=Statement(text=text, citations=[]),
        gaps=list(evidence.gaps),
        confidence="high",
        confidence_reason="Taken directly from the execution of this run; nothing was looked up.",
        synthesizer="template",
    )


def _confidence(
    evidence: EvidenceBundle, has_documents: bool, expects_tools: bool
) -> tuple[Confidence, str]:
    """Rate the answer by how much of the intended evidence is present.

    Missing tool results count against the answer only when the plan
    contained tool steps; a question about a procedure needs none.
    """
    if not evidence.tools and not has_documents:
        return "low", "Neither tool results nor documents were obtained."
    reasons: list[str] = []
    tools_missing = expects_tools and not evidence.tools
    if tools_missing:
        reasons.append("no tool result was obtained")
    if evidence.retrieval_confidence is not None and (
        not has_documents or evidence.retrieval_confidence not in _USABLE_RETRIEVAL
    ):
        reasons.append(f"document retrieval confidence is {evidence.retrieval_confidence}")
    if evidence.gaps:
        reasons.append(f"{len(evidence.gaps)} source(s) or step(s) did not contribute")
    if not reasons:
        if not expects_tools:
            return "high", "Current documents answer the question directly."
        return "high", "Tool results and current documents are both present and agree."
    level: Confidence = "low" if tools_missing else "medium"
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
