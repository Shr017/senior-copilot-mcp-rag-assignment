"""Answers about the previous answer, built from the stored run.

Two follow-up questions need no new tool call, because everything they ask
for was recorded when the run happened:

* "Which MCP server and tool handled each step?" is answered from the step
  records.
* "How did the document evidence influence the recommendation?" is answered
  from the evidence bundle and the statements that cited documents.

The statements cite the same evidence identifiers as the run they describe.
"""

from copilot.domain.answer import Answer, Statement
from copilot.domain.evidence import DOCUMENT_PREFIX
from copilot.domain.record import RunRecord
from copilot.domain.run import StepRun


def explain_trace(run: RunRecord) -> Answer:
    """Describe which server and tool handled each step of ``run``."""
    tool_steps = [step for step in run.steps if step.kind == "tool"]
    retrieval_steps = [step for step in run.steps if step.kind == "retrieval"]
    servers = sorted({step.server for step in tool_steps if step.server})
    incomplete = [step for step in run.steps if step.status != "completed"]
    summary = (
        f"The previous answer ran {len(run.steps)} step(s) under trace {run.trace_id}: "
        f"{len(tool_steps)} tool call(s) on {len(servers)} MCP server(s) "
        f"({', '.join(servers) or 'none'}) and {len(retrieval_steps)} document retrieval(s). "
        f"{len(incomplete)} step(s) did not complete."
    )
    cited = [step.evidence_id for step in run.steps if step.evidence_id]
    return Answer(
        summary=Statement(text=summary, citations=cited),
        findings=[
            _describe_step(index, step, run) for index, step in enumerate(run.steps, start=1)
        ],
        gaps=[
            f"{_subject(step)} ended as {step.status}"
            + (f": {step.error.message}" if step.error else "")
            + (f": {step.skip_reason}" if step.skip_reason else "")
            for step in incomplete
        ],
        confidence="high",
        confidence_reason="Taken directly from the recorded execution trace.",
        synthesizer="template",
    )


def explain_evidence(run: RunRecord) -> Answer:
    """Explain how retrieved documents shaped the recommendation of ``run``."""
    evidence = run.evidence
    previous = run.answer
    documents = evidence.documents
    if not documents:
        return Answer(
            summary=Statement(text="The previous answer used no document evidence.", citations=[]),
            gaps=list(evidence.gaps),
            confidence="high",
            confidence_reason="Taken directly from the recorded evidence.",
            synthesizer="template",
        )
    summary = (
        f"The previous answer used {len(documents)} document passage(s) retrieved for "
        f"'{evidence.retrieval_query}' with {evidence.retrieval_confidence} confidence."
    )
    document_actions = (
        [
            action
            for action in previous.recommended_actions
            if any(citation.startswith(DOCUMENT_PREFIX) for citation in action.citations)
        ]
        if previous is not None
        else []
    )
    gaps: list[str] = []
    if evidence.quarantined:
        gaps.append(
            f"{len(evidence.quarantined)} retrieved passage(s) were withheld because they "
            "contain instruction-like text."
        )
    return Answer(
        summary=Statement(text=summary, citations=[document.id for document in documents]),
        findings=[
            Statement(
                text=(
                    f"{document.citation} ({document.status}, relevance "
                    f"{document.fused_score:.3f})."
                ),
                citations=[document.id],
            )
            for document in documents
        ],
        recommended_actions=document_actions,
        evidence_influence=list(previous.evidence_influence) if previous is not None else [],
        conflicts=list(previous.conflicts) if previous is not None else [],
        gaps=gaps,
        confidence="high",
        confidence_reason="Taken directly from the recorded evidence.",
        synthesizer="template",
    )


def _subject(step: StepRun) -> str:
    return f"{step.server}.{step.tool}" if step.kind == "tool" else "Document retrieval"


def _describe_step(index: int, step: StepRun, run: RunRecord) -> Statement:
    """State what one step did.

    The statement is marked as supported even when it cites nothing, because
    its source is the recorded trace itself, not a piece of evidence.
    """
    timing = f"{step.duration_ms:.0f} ms" if step.duration_ms is not None else "no timing"
    text = (
        f"Step {index} ({step.step_id}): {_subject(step)} {step.status} in {timing} after "
        f"{step.attempts} attempt(s). Purpose: {step.purpose}."
    )
    if step.kind == "retrieval":
        citations = [doc.id for doc in run.evidence.documents if doc.step_id == step.step_id]
    else:
        citations = [step.evidence_id] if step.evidence_id else []
    return Statement(text=text, citations=citations)
