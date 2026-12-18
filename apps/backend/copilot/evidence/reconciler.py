"""The evidence reconciler: validate and combine what a run gathered.

After execution the copilot holds structured results from MCP tools and text
passages from documents. Before anything is written for the user, the
reconciler turns them into one evidence bundle:

* each completed tool step becomes tool evidence ``T1``, ``T2``, ...
* each retrieved passage becomes document evidence ``D1``, ``D2``, ...
* passages quarantined for instruction-like text are kept apart and are
  never given a citable identifier,
* every step that did not produce a result is recorded as a gap, in words,
* a superseded and a current revision of the same document retrieved
  together are recorded as a conflict, with the values on which they differ.

The answer may cite only identifiers that exist in this bundle.
"""

import re
from collections import defaultdict

from copilot.domain.evidence import (
    DOCUMENT_PREFIX,
    TOOL_PREFIX,
    Conflict,
    DocumentEvidence,
    EvidenceBundle,
    ToolEvidence,
)
from copilot.domain.plan import Plan
from copilot.domain.run import StepRun
from copilot.execution.executor import ExecutionResult
from copilot.retrieval.port import RetrievedPassage

SUPERSEDED = "superseded"
_QUARANTINE_PREFIX = "Q"
_WEAK_CONFIDENCE = "low"
_NO_CONFIDENCE = "none"

# A number followed by a unit, e.g. "0.5 bar", "30 minutes", "85 C".
_MEASUREMENT = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s*"
    r"(bar g|bar|mm/s|minutes|minute|hours|hour|seconds|second|days|day|percent|%|C)(?![\w/])"
)
_UNIT_ALIASES = {
    "minute": "minutes",
    "hour": "hours",
    "second": "seconds",
    "day": "days",
    "%": "percent",
    "bar g": "bar",
}


class EvidenceReconciler:
    """Builds the evidence bundle of a run."""

    def reconcile(self, plan: Plan, execution: ExecutionResult) -> EvidenceBundle:
        """Assemble evidence, gaps and conflicts from an executed plan.

        The step records in ``execution`` are updated with the evidence
        identifier under which each can be cited.
        """
        bundle = EvidenceBundle()
        runs = {run.step_id: run for run in execution.steps}
        seen_chunks: set[str] = set()

        for step in plan.steps:
            run = runs[step.id]
            if step.kind == "tool":
                if run.status == "completed":
                    run.evidence_id = f"{TOOL_PREFIX}{len(bundle.tools) + 1}"
                    bundle.tools.append(
                        ToolEvidence(
                            id=run.evidence_id,
                            step_id=run.step_id,
                            server=run.server or "",
                            tool=run.tool or "",
                            purpose=run.purpose,
                            arguments=run.arguments or {},
                            output=run.output,
                            trace_id=run.trace_id,
                        )
                    )
                continue

            outcome = execution.retrievals.get(step.id)
            if outcome is None:
                continue
            bundle.retrieval_query = outcome.query
            bundle.retrieval_confidence = outcome.confidence
            for passage in outcome.passages:
                if passage.chunk_id in seen_chunks:
                    continue
                seen_chunks.add(passage.chunk_id)
                identifier = f"{DOCUMENT_PREFIX}{len(bundle.documents) + 1}"
                bundle.documents.append(_to_evidence(identifier, step.id, passage))
            for passage in outcome.quarantined:
                identifier = f"{_QUARANTINE_PREFIX}{len(bundle.quarantined) + 1}"
                bundle.quarantined.append(_to_evidence(identifier, step.id, passage))
            if outcome.confidence == _NO_CONFIDENCE:
                bundle.gaps.append(f"No supporting document was found for '{outcome.query}'.")
            elif outcome.confidence == _WEAK_CONFIDENCE:
                bundle.gaps.append(
                    "The retrieved documents match the request only weakly "
                    f"({outcome.confidence_reason})."
                )

        bundle.gaps.extend(_gap_for(run) for run in execution.steps if _is_gap(run))
        bundle.conflicts = find_revision_conflicts(bundle.documents)
        return bundle


def find_revision_conflicts(documents: list[DocumentEvidence]) -> list[Conflict]:
    """Report documents retrieved in both a current and a superseded revision.

    Where the same section was retrieved from both revisions, the description
    names the measurements that appear in one and not in the other, which is
    where a reader is most likely to be misled. Passages from different
    sections are not compared, because their values describe different things.
    """
    by_document: dict[str, list[DocumentEvidence]] = defaultdict(list)
    for document in documents:
        by_document[document.doc_id].append(document)

    conflicts: list[Conflict] = []
    for doc_id, passages in by_document.items():
        current = [item for item in passages if item.status != SUPERSEDED]
        superseded = [item for item in passages if item.status == SUPERSEDED]
        if not current or not superseded:
            continue
        current_revision = current[0].revision
        old_revision = superseded[0].revision
        description = (
            f"{doc_id} was retrieved in revision {old_revision} (superseded) and revision "
            f"{current_revision} (current). Revision {current_revision} is authoritative."
        )
        for section in sorted({_section(item) for item in superseded}):
            old_values = _measurements([i for i in superseded if _section(i) == section])
            new_values = _measurements([i for i in current if _section(i) == section])
            if not new_values or old_values == new_values:
                continue
            description += (
                f" In section '{section}' revision {old_revision} states "
                f"{_join(sorted(old_values - new_values))}; revision {current_revision} "
                f"states {_join(sorted(new_values - old_values))}."
            )
        conflicts.append(
            Conflict(
                description=description,
                evidence_ids=[item.id for item in current] + [item.id for item in superseded],
            )
        )
    return conflicts


def _section(document: DocumentEvidence) -> str:
    """Return the heading a passage sits under, in a form comparable across revisions."""
    return document.section_path[-1].strip().lower() if document.section_path else ""


def _measurements(passages: list[DocumentEvidence]) -> set[str]:
    values: set[str] = set()
    for passage in passages:
        for number, unit in _MEASUREMENT.findall(passage.text):
            values.add(f"{number} {_UNIT_ALIASES.get(unit, unit)}")
    return values


def _join(values: list[str]) -> str:
    return ", ".join(values) if values else "no differing value"


def _to_evidence(identifier: str, step_id: str, passage: RetrievedPassage) -> DocumentEvidence:
    return DocumentEvidence(id=identifier, step_id=step_id, **passage.model_dump())


def _is_gap(run: StepRun) -> bool:
    return run.status in ("failed", "skipped", "awaiting_approval", "rejected")


def _gap_for(run: StepRun) -> str:
    """Describe in one sentence what a step failed to contribute."""
    subject = f"{run.server}.{run.tool}" if run.kind == "tool" else "Document retrieval"
    if run.status == "failed" and run.error is not None:
        return f"{subject} failed ({run.error.code}): {run.error.message}"
    if run.status == "skipped":
        return f"{subject} was skipped: {run.skip_reason}"
    if run.status == "awaiting_approval":
        return f"{subject} changes data and is waiting for your approval."
    if run.status == "rejected":
        return f"{subject} was rejected and not carried out."
    return f"{subject} did not complete."
