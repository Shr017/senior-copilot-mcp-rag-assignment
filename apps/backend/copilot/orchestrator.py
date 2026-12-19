"""The copilot orchestrator: one user turn from request to grounded answer.

A turn runs through fixed stages, each owned by one collaborator:

1. Discovery is refreshed if needed, and the reference time is read from the
   alarm system through MCP.
2. The planner decides: a plan, a clarification, or a recall of the previous
   answer.
3. The executor runs the plan across MCP servers and the document retriever.
4. The reconciler combines the results into one evidence bundle.
5. The synthesizer writes the answer, citing that evidence.
6. The run is stored, so later turns and the GUI can refer to it.

Every stage publishes events. Nothing here knows about HTTP; the caller
supplies the function that receives the events.
"""

import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from copilot.domain.events import EventType, RunEvent
from copilot.domain.evidence import EvidenceBundle
from copilot.domain.plan import Plan
from copilot.domain.record import (
    AssetMemory,
    ConversationContext,
    RunFailure,
    RunRecord,
    TurnMemory,
)
from copilot.domain.run import RunStatus, StepRun, StepStatus
from copilot.evidence.reconciler import EvidenceReconciler
from copilot.execution.executor import PlanExecutor, RunContext
from copilot.planning.base import Clarification, Planner, PlanningContext, Recall
from copilot.recall import explain_evidence, explain_trace
from copilot.registry.registry import ToolRegistry
from copilot.store.sqlite_store import CopilotStore
from copilot.synthesis.base import SynthesisRequest, Synthesizer
from opskit.logging import get_logger
from opskit.timeutil import elapsed_ms, parse_iso, utc_now
from opskit.tracing import TraceContext, bind_trace, new_request_id, new_trace_id

logger = get_logger(__name__)

type EventPublisher = Callable[[RunEvent], Awaitable[None]]

CLOCK_SERVER = "alarm-management"
CLOCK_TOOL = "get_system_status"
CLOCK_FIELD = "reference_time"
ASSET_SEARCH_TOOL = "search_assets"
_RUN_PREFIX = "run-"
_CONVERSATION_PREFIX = "conv-"
_RECENT_RUNS = 5
_SYSTEM_CLOCK = "the alarm management system"
_LOCAL_CLOCK = "the copilot's own clock, because the alarm system's clock was unavailable"
# The event with which a stored step is shown again. A write that was
# rejected, or whose approval was never given, is shown as skipped: it did
# not run. Steps in any other state have nothing to replay.
_REPLAY_EVENTS: dict[StepStatus, EventType] = {
    "completed": "step_completed",
    "failed": "step_failed",
    "skipped": "step_skipped",
    "awaiting_approval": "step_skipped",
    "rejected": "step_skipped",
}


def new_run_id() -> str:
    """Return a fresh run identifier."""
    return f"{_RUN_PREFIX}{uuid.uuid4().hex}"


def new_conversation_id() -> str:
    """Return a fresh conversation identifier."""
    return f"{_CONVERSATION_PREFIX}{uuid.uuid4().hex}"


@dataclass(slots=True)
class _Progress:
    """What a run has produced so far, kept for the record if it fails."""

    plan: Plan | None = None
    steps: list[StepRun] = field(default_factory=list)
    evidence: EvidenceBundle | None = None


class _Publisher:
    """Numbers the events of one run and hands them to the caller."""

    def __init__(self, run_id: str, publish: EventPublisher) -> None:
        self._run_id = run_id
        self._publish = publish
        self._sequence = 0

    async def __call__(self, event_type: EventType, data: dict[str, Any]) -> None:
        self._sequence += 1
        await self._publish(
            RunEvent(
                type=event_type,
                run_id=self._run_id,
                sequence=self._sequence,
                timestamp=utc_now(),
                data=data,
            )
        )


class CopilotOrchestrator:
    """Runs user turns."""

    def __init__(
        self,
        *,
        registry: ToolRegistry,
        planner: Planner,
        executor: PlanExecutor,
        reconciler: EvidenceReconciler,
        synthesizer: Synthesizer,
        store: CopilotStore,
        mode: str,
        discovery_max_age_seconds: float,
    ) -> None:
        self._registry = registry
        self._planner = planner
        self._executor = executor
        self._reconciler = reconciler
        self._synthesizer = synthesizer
        self._store = store
        self._mode = mode
        self._discovery_max_age = discovery_max_age_seconds

    async def run_turn(
        self,
        message: str,
        conversation_id: str,
        publish: EventPublisher,
        *,
        run_id: str | None = None,
    ) -> RunRecord:
        """Handle one request and return the stored record of the run.

        The method does not raise for failures of tools, retrieval or the
        language model; those are reported in the answer. An unexpected
        failure of the orchestration itself is published as ``run_failed``
        followed by ``run_completed`` with status ``failed``, and stored with
        the plan, steps and evidence gathered until then.
        """
        identifier = run_id or new_run_id()
        trace = TraceContext(
            trace_id=new_trace_id(),
            request_id=new_request_id(),
            conversation_id=conversation_id,
            # The run identifier travels with every tool call and reaches the
            # source system as ``x-metadata-tag``, so its logs can be found
            # from a run shown in the GUI.
            metadata_tag=identifier,
        )
        emit = _Publisher(identifier, publish)
        started_at = utc_now()
        started = time.perf_counter()

        def record(status: RunStatus, **fields: Any) -> RunRecord:
            return RunRecord(
                run_id=identifier,
                conversation_id=conversation_id,
                request_id=trace.request_id or "",
                trace_id=trace.trace_id,
                message=message,
                mode=self._mode,
                status=status,
                created_at=started_at,
                duration_ms=elapsed_ms(started),
                **fields,
            )

        with bind_trace(trace):
            logger.info("run_started", run_id=identifier)
            await emit(
                "run_started",
                {
                    "conversation_id": conversation_id,
                    "request_id": trace.request_id,
                    "trace_id": trace.trace_id,
                    "message": message,
                    "mode": self._mode,
                },
            )
            progress = _Progress()
            try:
                result = await self._run(
                    message, conversation_id, identifier, trace, emit, record, progress
                )
            except Exception as error:
                # The last line of defence: whatever went wrong, the user gets
                # a terminated run with a reason instead of a hanging stream,
                # and the record keeps everything that was done until then.
                logger.exception("run_crashed", run_id=identifier)
                failure = RunFailure(
                    code="INTERNAL",
                    message=(
                        f"The run failed unexpectedly ({type(error).__name__}). "
                        f"Trace {trace.trace_id} identifies it in the logs."
                    ),
                )
                result = record(
                    "failed",
                    plan=progress.plan,
                    steps=progress.steps,
                    evidence=progress.evidence or EvidenceBundle(),
                    error=failure,
                )
                await emit("run_failed", {"error": failure.model_dump()})
            try:
                await self._store.save_run(result)
            except Exception:
                # The answer has been delivered; losing the stored copy must
                # not turn into a failure of the application.
                logger.exception("run_not_stored", run_id=identifier)
            await emit(
                "run_completed", {"status": result.status, "duration_ms": result.duration_ms}
            )
            logger.info(
                "run_finished",
                run_id=identifier,
                outcome=result.status,
                duration_ms=result.duration_ms,
            )
            return result

    async def _run(
        self,
        message: str,
        conversation_id: str,
        run_id: str,
        trace: TraceContext,
        emit: _Publisher,
        record: Callable[..., RunRecord],
        progress: _Progress,
    ) -> RunRecord:
        await self._registry.ensure_fresh(self._discovery_max_age)
        conversation = await self._conversation(conversation_id)
        now, now_source = await self._reference_time(trace)
        outcome = await self._planner.plan(
            PlanningContext(
                message=message,
                now=now,
                now_source=now_source,
                conversation=conversation,
                catalog=self._registry.catalog(),
            )
        )

        if isinstance(outcome, Clarification):
            clarification = {"question": outcome.question, "suggestions": outcome.suggestions}
            await emit("clarification_requested", clarification)
            return record("clarification", clarification=clarification, memory=conversation.memory)

        if isinstance(outcome, Recall):
            previous = conversation.last_run
            if previous is None:
                raise RuntimeError("a recall was planned without a previous run")
            return await self._recall(outcome, previous, emit, record)

        plan = progress.plan = outcome
        await emit("plan_created", {"plan": plan.model_dump(mode="json")})
        execution = await self._executor.execute(
            plan, RunContext(run_id=run_id, conversation_id=conversation_id, trace=trace), emit
        )
        progress.steps = execution.steps
        evidence = progress.evidence = self._reconciler.reconcile(plan, execution)
        await emit("evidence_ready", {"evidence": evidence.model_dump(mode="json")})
        answer = await self._synthesizer.synthesize(
            SynthesisRequest(message=message, plan=plan, evidence=evidence)
        )
        await emit(
            "answer_completed",
            {
                "answer": answer.model_dump(mode="json"),
                "steps": [step.model_dump(mode="json") for step in execution.steps],
            },
        )
        return record(
            _status(execution.steps),
            plan=plan,
            steps=execution.steps,
            evidence=evidence,
            answer=answer,
            memory=_remember(plan, evidence, conversation.memory),
        )

    async def _recall(
        self,
        recall: Recall,
        previous: RunRecord,
        emit: _Publisher,
        record: Callable[..., RunRecord],
    ) -> RunRecord:
        """Answer a question about the previous run from what was stored."""
        intent = "explain_trace" if recall.target == "trace" else "explain_evidence"
        plan = (previous.plan or Plan(intent=intent, goal=previous.message)).model_copy(
            update={"intent": intent, "planner": "memory"}
        )
        await emit("plan_created", {"plan": plan.model_dump(mode="json"), "replayed": True})
        for step in previous.steps:
            event = _REPLAY_EVENTS.get(step.status)
            if event is not None:
                await emit(event, {"step": step.model_dump(mode="json"), "replayed": True})
        await emit("evidence_ready", {"evidence": previous.evidence.model_dump(mode="json")})
        answer = explain_trace(previous) if recall.target == "trace" else explain_evidence(previous)
        await emit(
            "answer_completed",
            {
                "answer": answer.model_dump(mode="json"),
                "steps": [step.model_dump(mode="json") for step in previous.steps],
            },
        )
        return record(
            "completed",
            plan=plan,
            steps=previous.steps,
            evidence=previous.evidence,
            answer=answer,
            memory=previous.memory,
        )

    async def _conversation(self, conversation_id: str) -> ConversationContext:
        """Load what earlier turns of this conversation left behind."""
        runs = await self._store.list_runs(conversation_id)
        answered = [run for run in runs if run.answer is not None]
        remembered = [run.memory for run in runs if run.memory is not None]
        return ConversationContext(
            conversation_id=conversation_id,
            turn_count=len(runs),
            memory=remembered[-1] if remembered else None,
            last_run=answered[-1] if answered else None,
            recent_runs=answered[-_RECENT_RUNS:],
        )

    async def _reference_time(self, trace: TraceContext) -> tuple[datetime, str]:
        """Read "now" from the alarm system, so relative periods match its data.

        The copilot's own clock is the fallback. A plan made with it says so
        in its assumptions.
        """
        if self._registry.find_tool(CLOCK_SERVER, CLOCK_TOOL) is not None:
            outcome = await self._registry.call_tool(CLOCK_SERVER, CLOCK_TOOL, {}, trace)
            value = outcome.output.get(CLOCK_FIELD) if isinstance(outcome.output, dict) else None
            if outcome.ok and isinstance(value, str):
                try:
                    return parse_iso(value), _SYSTEM_CLOCK
                except ValueError:
                    logger.warning("reference_time_unreadable", value=value)
        return utc_now(), _LOCAL_CLOCK


def _status(steps: list[StepRun]) -> RunStatus:
    """A run is partial when any of its steps failed or was skipped."""
    degraded = any(step.status in ("failed", "skipped") for step in steps)
    return "partial" if degraded else "completed"


def _remember(plan: Plan, evidence: EvidenceBundle, earlier: TurnMemory | None) -> TurnMemory:
    """Record what a follow-up turn may take for granted.

    The asset is whatever this turn resolved through the asset search. When
    the turn resolved none, the asset of the earlier turn is kept.
    """
    asset = earlier.asset if earlier is not None else None
    for item in evidence.tools:
        results = item.output.get("results") if isinstance(item.output, dict) else None
        if item.tool == ASSET_SEARCH_TOOL and results:
            try:
                asset = AssetMemory.model_validate(results[0])
            except ValidationError:
                logger.warning("asset_not_remembered", evidence_id=item.id)
            break
    return TurnMemory(intent=plan.intent, asset=asset, time_range=plan.time_range)
