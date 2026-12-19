"""What a step that produced no result is called in the gaps of a run.

The wording is in one place because two parts of the copilot need it: the
reconciler, when it assembles the evidence of a run, and the approval
service, when a decision changes a step after the run has ended.
"""

from copilot.domain.run import StepRun

_GAP_STATUSES = frozenset({"failed", "skipped", "awaiting_approval", "rejected"})


def step_subject(run: StepRun) -> str:
    """Name what a step addressed: 'server.tool', or the document index."""
    return f"{run.server}.{run.tool}" if run.kind == "tool" else "Document retrieval"


def describe_gap(run: StepRun) -> str | None:
    """Say in one sentence what a step failed to contribute.

    Returns:
        The sentence, or None for a step that contributed its result.
    """
    if run.status not in _GAP_STATUSES:
        return None
    subject = step_subject(run)
    if run.status == "failed" and run.error is not None:
        return f"{subject} failed ({run.error.code}): {run.error.message}"
    if run.status == "skipped":
        reason = run.skip_reason or (run.error.message if run.error is not None else None)
        return f"{subject} was skipped: {reason or 'no reason was recorded'}"
    if run.status == "awaiting_approval":
        return f"{subject} changes data and is waiting for your approval."
    if run.status == "rejected":
        return f"{subject} was rejected and not carried out."
    return f"{subject} did not complete."
