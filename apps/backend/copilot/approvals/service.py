"""Human approval of write operations.

A plan may contain a step that changes data, such as filing an issue. The
executor never runs such a step. It asks this service to record an approval
request, and the run ends with the step waiting.

When the user decides, ``decide`` is called. On approval, and only then, the
service signs an approval token for the exact arguments that were shown to
the user and calls the tool with it. The MCP server verifies the token before
doing anything. The signing key is held here and on the servers; it is never
part of a prompt, a plan or a tool result.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import anyio

from copilot.domain.approval import ApprovalDecision, ApprovalRequest, ApprovalStatus
from copilot.domain.evidence import EvidenceBundle
from copilot.domain.plan import PlanStep
from copilot.domain.run import StepError, StepRun
from copilot.evidence.gaps import describe_gap, step_subject
from copilot.registry.registry import ToolRegistry
from copilot.store.sqlite_store import CopilotStore
from opskit.approval import APPROVAL_ARGUMENT, ApprovalSigner
from opskit.logging import get_logger
from opskit.timeutil import utc_now
from opskit.tracing import TraceContext

logger = get_logger(__name__)

APPROVAL_NOT_CONFIGURED = "APPROVAL_NOT_CONFIGURED"
APPROVAL_EXPIRED = "APPROVAL_EXPIRED"
# How long a signed token is valid. The token is used at once, so this only
# has to cover the call from the copilot to the MCP server; a person's time to
# decide is governed by the request's own expiry.
TOKEN_TTL_SECONDS = 60
_APPROVAL_PREFIX = "apr-"
_TITLE_ARGUMENTS = ("title", "name", "summary")
_MAX_SUMMARY_LENGTH = 160


class ApprovalNotFoundError(Exception):
    """No approval request has the given identifier."""


class ApprovalStateError(Exception):
    """The approval request was already decided or has expired.

    Attributes:
        status: The state the request is in, for a client that wants to show
            more than the message.
    """

    def __init__(self, message: str, status: ApprovalStatus) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class ApprovalOutcome:
    """What happened after a decision.

    Attributes:
        approval: The approval request in its final state.
        step: The plan step as it now stands in the stored run.
        output: The tool's result when the write was executed.
        error: Why the write failed, when it did.
        gaps: What the run still lacks now that the decision is made, or None
            when the run is not stored.
    """

    approval: ApprovalRequest
    step: StepRun | None
    output: Any = None
    error: StepError | None = None
    gaps: list[str] | None = None


@dataclass(frozen=True, slots=True)
class _Effect:
    """A decided step and the gaps of its run, as they now stand in the store."""

    step: StepRun | None = None
    gaps: list[str] | None = None


class ApprovalService:
    """Records approval requests and carries out approved writes."""

    def __init__(
        self,
        store: CopilotStore,
        registry: ToolRegistry,
        signer: ApprovalSigner | None,
        *,
        ttl_seconds: int,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        """Create the service.

        Args:
            store: Where approval requests and runs are kept.
            registry: Used to call the write tool once approved.
            signer: Signs approval tokens. None when no signing key is
                configured; approvals can then be requested and rejected, but
                an approved write fails with a clear message.
            ttl_seconds: How long a request may wait for a decision.
            clock: Source of the current time.
        """
        self._store = store
        self._registry = registry
        self._signer = signer
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._decision_lock = anyio.Lock()

    async def request(
        self, *, run_id: str, conversation_id: str, step: PlanStep, arguments: dict[str, Any]
    ) -> ApprovalRequest:
        """Record that ``step`` is waiting for a human decision.

        An ``approval`` value among the arguments is discarded. Only the token
        this service signs after the decision may occupy that argument.
        """
        arguments = {key: value for key, value in arguments.items() if key != APPROVAL_ARGUMENT}
        now = self._clock()
        approval = ApprovalRequest(
            approval_id=f"{_APPROVAL_PREFIX}{uuid.uuid4().hex}",
            run_id=run_id,
            conversation_id=conversation_id,
            step_id=step.id,
            server=step.server or "",
            tool=step.tool or "",
            arguments=arguments,
            summary=_summarise(step, arguments),
            created_at=now,
            expires_at=now + timedelta(seconds=self._ttl_seconds),
        )
        await self._store.save_approval(approval)
        logger.info(
            "approval_requested",
            approval_id=approval.approval_id,
            mcp_server=approval.server,
            mcp_tool=approval.tool,
        )
        return approval

    async def list_for_run(self, run_id: str) -> list[ApprovalRequest]:
        """Return the approvals a run asked for, as they stand now.

        A request that is still pending after its deadline is reported as
        expired. Nothing is written: the stored request changes state when
        somebody tries to decide it.
        """
        now = self._clock()
        return [
            approval.model_copy(update={"status": "expired"})
            if approval.status == "pending" and now >= approval.expires_at
            else approval
            for approval in await self._store.list_approvals(run_id)
        ]

    async def decide(
        self, approval_id: str, decision: ApprovalDecision, trace: TraceContext
    ) -> ApprovalOutcome:
        """Apply the user's decision.

        The request's status is checked and changed under a lock, so two
        simultaneous approvals of one request cannot both execute the write.
        An approved request is recorded as ``executing`` before the write is
        sent and the lock is released; the write itself runs outside the lock,
        so a slow source system does not hold up other decisions.

        A write is sent at most once. If recording its result fails, the
        request stays ``executing`` and cannot be approved again, because the
        write may have happened.

        Raises:
            ApprovalNotFoundError: If the request does not exist.
            ApprovalStateError: If it was already decided or has expired.
        """
        async with self._decision_lock:
            approval = await self._store.get_approval(approval_id)
            if approval is None:
                raise ApprovalNotFoundError(f"approval {approval_id!r} does not exist")
            if approval.status != "pending":
                raise ApprovalStateError(f"approval is already {approval.status}", approval.status)
            if await self._store.get_run(approval.run_id) is None:
                # The run that asked for this approval has not been stored yet.
                # Deciding now would leave its trace out of step with reality.
                raise ApprovalStateError(
                    "the run is still in progress; decide once it has finished", approval.status
                )
            now = self._clock()
            if now >= approval.expires_at:
                expired = await self._finish(approval, "expired", now)
                await self._record_effect(
                    expired,
                    status="skipped",
                    error=StepError(
                        code=APPROVAL_EXPIRED,
                        message="The approval request expired before a decision was made.",
                    ),
                )
                raise ApprovalStateError("approval has expired; ask the copilot again", "expired")

            if decision == "reject":
                finished = await self._finish(approval, "rejected", now)
                effect = await self._record_effect(finished, status="rejected")
                return ApprovalOutcome(approval=finished, step=effect.step, gaps=effect.gaps)

            if self._signer is None:
                error = StepError(
                    code=APPROVAL_NOT_CONFIGURED,
                    message=(
                        "APPROVAL_SIGNING_KEY is not configured, so writes cannot be authorised."
                    ),
                )
                finished = await self._finish(approval, "failed", now)
                effect = await self._record_effect(finished, status="failed", error=error)
                return ApprovalOutcome(
                    approval=finished, step=effect.step, error=error, gaps=effect.gaps
                )

            claimed = await self._finish(approval, "executing", now)
            token = self._signer.issue(
                f"{claimed.server}.{claimed.tool}", claimed.arguments, TOKEN_TTL_SECONDS
            )

        return await self._execute(claimed, token, now, trace)

    async def _execute(
        self, approval: ApprovalRequest, token: str, now: datetime, trace: TraceContext
    ) -> ApprovalOutcome:
        """Send the approved write and record how it ended."""
        outcome = await self._registry.call_tool(
            approval.server,
            approval.tool,
            {**approval.arguments, APPROVAL_ARGUMENT: token},
            trace,
        )
        finished = await self._finish(approval, "executed" if outcome.ok else "failed", now)
        effect = await self._record_effect(
            finished,
            status="completed" if outcome.ok else "failed",
            output=outcome.output,
            error=outcome.error,
            attempts=outcome.attempts,
            duration_ms=outcome.duration_ms,
            trace_id=trace.trace_id,
            finished_at=self._clock(),
        )
        logger.info(
            "approval_executed",
            approval_id=approval.approval_id,
            mcp_server=approval.server,
            mcp_tool=approval.tool,
            outcome="ok" if outcome.ok else "error",
        )
        return ApprovalOutcome(
            approval=finished,
            step=effect.step,
            output=outcome.output,
            error=outcome.error,
            gaps=effect.gaps,
        )

    async def _finish(
        self, approval: ApprovalRequest, status: ApprovalStatus, now: datetime
    ) -> ApprovalRequest:
        finished = approval.model_copy(update={"status": status, "decided_at": now})
        await self._store.save_approval(finished)
        return finished

    async def _record_effect(self, approval: ApprovalRequest, **changes: Any) -> _Effect:
        """Write the decision's effect into the stored run, so the trace stays truthful.

        The step is changed and the gaps of the run's evidence are brought in
        line with it. The answer is left alone: it is what the copilot said
        before the decision was made.
        """
        record = await self._store.get_run(approval.run_id)
        if record is None:
            return _Effect()
        updated: StepRun | None = None
        evidence = record.evidence
        steps: list[StepRun] = []
        for step in record.steps:
            if step.step_id == approval.step_id:
                updated = step.model_copy(update=changes)
                evidence = _after_decision(evidence, step, updated)
                step = updated
            steps.append(step)
        await self._store.save_run(record.model_copy(update={"steps": steps, "evidence": evidence}))
        return _Effect(step=updated, gaps=list(evidence.gaps))


def _after_decision(evidence: EvidenceBundle, before: StepRun, after: StepRun) -> EvidenceBundle:
    """Return the evidence of a run with its gaps describing the decided step.

    A write that was carried out is no longer a gap; one that was rejected,
    failed or expired stays a gap, with the sentence that now applies.
    """
    gaps = list(evidence.gaps)
    stale, current = describe_gap(before), describe_gap(after)
    replacement = [] if current is None else [current]
    if stale in gaps:
        position = gaps.index(stale)
        gaps[position : position + 1] = replacement
    else:
        gaps.extend(replacement)
    waiting = list(evidence.awaiting_approval)
    subject = step_subject(before)
    if after.status != "awaiting_approval" and subject in waiting:
        waiting.remove(subject)
    return evidence.model_copy(update={"gaps": gaps, "awaiting_approval": waiting})


def _summarise(step: PlanStep, arguments: dict[str, Any]) -> str:
    """Describe the pending write in one line for the approval dialog."""
    subject = next(
        (str(arguments[key]) for key in _TITLE_ARGUMENTS if isinstance(arguments.get(key), str)),
        "",
    )
    summary = f"{step.server}.{step.tool}: {subject}" if subject else f"{step.server}.{step.tool}"
    return summary[:_MAX_SUMMARY_LENGTH]
