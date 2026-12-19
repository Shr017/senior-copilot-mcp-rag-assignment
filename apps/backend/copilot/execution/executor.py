"""The plan executor.

The executor runs a prepared plan. In each round it starts every step whose
dependencies have completed, up to a concurrency limit, and waits for them.
A step whose dependency failed is skipped, and the run goes on with whatever
is still possible, so one failing source never costs the whole answer.

For each step the executor resolves the bindings to earlier outputs, calls
the tool registry or the document retriever, and records what happened:
arguments, output or error, attempts, timing and trace identifier. Every
state change is published as an event, which is what the GUI draws its
execution graph from.

Write steps are never executed here. They are handed to the approval service
and left waiting for a person. A write step that asks to be repeated for each
element of a list is refused.
"""

import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import anyio

from copilot.approvals.service import ApprovalService
from copilot.domain.approval import ApprovalRequest
from copilot.domain.events import EventType
from copilot.domain.plan import ITEM_SCOPE, Plan, PlanStep
from copilot.domain.run import StepError, StepRun
from copilot.planning.bindings import BindingError, as_text, resolve
from copilot.registry.registry import ToolCallOutcome, ToolRegistry, validate_arguments
from copilot.retrieval.port import DocumentRetriever, RetrievalOutcome, RetrievalRequest
from opskit.approval import APPROVAL_ARGUMENT
from opskit.logging import get_logger
from opskit.timeutil import utc_now
from opskit.tracing import TraceContext

logger = get_logger(__name__)

type EventSink = Callable[[EventType, dict[str, Any]], Awaitable[None]]

BINDING_FAILED = "BINDING_FAILED"
TOOL_UNAVAILABLE = "TOOL_UNAVAILABLE"
RETRIEVAL_FAILED = "RETRIEVAL_FAILED"
FAN_OUT_FAILED = "FAN_OUT_FAILED"
WRITE_NOT_ALLOWED = "WRITE_NOT_ALLOWED"

_MILLISECONDS = 1000.0
_ENDED_WITHOUT_RESULT = frozenset({"failed", "skipped", "awaiting_approval", "rejected"})


@dataclass(frozen=True, slots=True)
class RunContext:
    """Identity of the run a plan is executed for."""

    run_id: str
    conversation_id: str
    trace: TraceContext


@dataclass(slots=True)
class ExecutionResult:
    """Everything a plan execution produced.

    Attributes:
        steps: One record per plan step, in plan order.
        retrievals: The full retrieval outcome of each retrieval step, keyed
            by step identifier. Step records hold only a summary of it.
        approvals: Approval requests raised for write steps.
    """

    steps: list[StepRun]
    retrievals: dict[str, RetrievalOutcome] = field(default_factory=dict)
    approvals: list[ApprovalRequest] = field(default_factory=list)


class PlanExecutor:
    """Runs prepared plans against the tool registry and the document retriever."""

    def __init__(
        self,
        registry: ToolRegistry,
        retriever: DocumentRetriever,
        approvals: ApprovalService,
        *,
        max_parallel_steps: int,
        max_fan_out: int,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.registry = registry
        self.retriever = retriever
        self.approvals = approvals
        self.max_parallel_steps = max_parallel_steps
        self.max_fan_out = max_fan_out
        self.clock = clock

    async def execute(self, plan: Plan, context: RunContext, emit: EventSink) -> ExecutionResult:
        """Run every step of ``plan`` that can run and return the full record."""
        execution = _Execution(self, plan, context, emit)
        return await execution.run()


class _Execution:
    """The state of one plan execution."""

    def __init__(
        self, executor: PlanExecutor, plan: Plan, context: RunContext, emit: EventSink
    ) -> None:
        self._executor = executor
        self._plan = plan
        self._context = context
        self._emit = emit
        self._runs: dict[str, StepRun] = {
            step.id: StepRun(
                step_id=step.id,
                kind=step.kind,
                purpose=step.purpose,
                server=step.server,
                tool=step.tool,
                depends_on=list(step.depends_on),
            )
            for step in plan.steps
        }
        self._outputs: dict[str, Any] = {}
        self._result = ExecutionResult(steps=[])
        self._limiter = anyio.CapacityLimiter(executor.max_parallel_steps)

    async def run(self) -> ExecutionResult:
        waiting = list(self._plan.steps)
        while waiting:
            ready: list[PlanStep] = []
            later: list[PlanStep] = []
            skipped = 0
            for step in waiting:
                blocker = self._failed_dependency(step)
                if blocker is not None and not _survives_failed_dependency(step):
                    await self._skip(step, blocker)
                    skipped += 1
                elif blocker is not None or self._dependencies_completed(step):
                    ready.append(step)
                else:
                    later.append(step)
            if not ready and not skipped:
                # Cannot happen for a validated plan, whose steps form a DAG.
                # Stop instead of spinning if that guarantee is ever broken.
                logger.error("plan_execution_stalled", steps=[step.id for step in later])
                break
            async with anyio.create_task_group() as group:
                for step in ready:
                    group.start_soon(self._run_limited, step)
            waiting = later
        self._result.steps = [self._runs[step.id] for step in self._plan.steps]
        return self._result

    # --- scheduling ---------------------------------------------------------

    def _dependencies_completed(self, step: PlanStep) -> bool:
        return all(self._runs[name].status == "completed" for name in step.depends_on)

    def _failed_dependency(self, step: PlanStep) -> StepRun | None:
        """Return a dependency that ended without completing, if there is one."""
        for name in step.depends_on:
            dependency = self._runs[name]
            if dependency.status in _ENDED_WITHOUT_RESULT:
                return dependency
        return None

    async def _run_limited(self, step: PlanStep) -> None:
        async with self._limiter:
            await self._run_step(step)

    # --- one step -----------------------------------------------------------

    async def _run_step(self, step: PlanStep) -> None:
        run = self._runs[step.id]
        run.started_at = self._executor.clock()
        run.trace_id = self._context.trace.trace_id
        started = time.perf_counter()
        try:
            if step.unavailable_reason is not None:
                self._fail(run, StepError(code=TOOL_UNAVAILABLE, message=step.unavailable_reason))
            elif step.kind == "retrieval":
                await self._run_retrieval(step, run)
            else:
                await self._run_tool(step, run)
        finally:
            run.finished_at = self._executor.clock()
            run.duration_ms = round((time.perf_counter() - started) * _MILLISECONDS, 2)
        if run.status == "completed":
            self._outputs[step.id] = run.output
            await self._emit("step_completed", {"step": run.model_dump(mode="json")})
        elif run.status == "failed":
            await self._emit("step_failed", {"step": run.model_dump(mode="json")})
        logger.info(
            "step_finished",
            step_id=step.id,
            mcp_server=step.server,
            mcp_tool=step.tool,
            outcome=run.status,
            duration_ms=run.duration_ms,
            retry_count=max(0, run.attempts - 1),
            error_code=run.error.code if run.error else None,
        )

    async def _run_tool(self, step: PlanStep, run: StepRun) -> None:
        server, tool = _target(step)
        descriptor = self._executor.registry.find_tool(server, tool)
        if descriptor is None:
            reason = self._executor.registry.explain_missing(server, tool)
            self._fail(run, StepError(code=TOOL_UNAVAILABLE, message=reason))
            return

        if step.for_each is not None:
            if descriptor.requires_approval:
                # The validator rejects such a plan. This check stands on its
                # own, so that no path leads from a plan to an unapproved write.
                self._fail(
                    run,
                    StepError(
                        code=WRITE_NOT_ALLOWED,
                        message=f"{descriptor.qualified_name} changes data and cannot be "
                        "called for each element of a list.",
                    ),
                )
                return
            await self._run_fan_out(step, run)
            return

        try:
            arguments = resolve(step.arguments, self._outputs)
        except BindingError as error:
            self._fail(run, StepError(code=BINDING_FAILED, message=str(error)))
            return
        run.arguments = arguments

        if descriptor.requires_approval:
            # Nobody should be asked to approve a call the tool would refuse.
            invalid = validate_arguments(
                descriptor, arguments, not_yet_known=frozenset({APPROVAL_ARGUMENT})
            )
            if invalid is not None:
                self._fail(run, invalid)
                return
            approval = await self._executor.approvals.request(
                run_id=self._context.run_id,
                conversation_id=self._context.conversation_id,
                step=step,
                arguments=arguments,
            )
            run.status = "awaiting_approval"
            run.approval_id = approval.approval_id
            self._result.approvals.append(approval)
            await self._emit(
                "approval_required",
                {
                    "approval": approval.model_dump(mode="json"),
                    "step": run.model_dump(mode="json"),
                },
            )
            return

        run.status = "running"
        await self._emit("step_started", {"step_id": step.id, "attempt": 1, "arguments": arguments})
        outcome = await self._call(step, run, arguments)
        self._record(run, outcome)

    async def _run_fan_out(self, step: PlanStep, run: StepRun) -> None:
        """Call the tool once per element of the list ``for_each`` resolves to."""
        try:
            elements = resolve(step.for_each or "", self._outputs)
        except BindingError as error:
            self._fail(run, StepError(code=BINDING_FAILED, message=str(error)))
            return
        if not isinstance(elements, list):
            self._fail(
                run, StepError(code=BINDING_FAILED, message="for_each did not resolve to a list")
            )
            return
        limit = min(step.max_items or self._executor.max_fan_out, self._executor.max_fan_out)
        selected = elements[:limit]
        run.arguments = {"for_each": selected, "template": step.arguments}
        run.status = "running"
        await self._emit(
            "step_started", {"step_id": step.id, "attempt": 1, "arguments": run.arguments}
        )

        items: list[dict[str, Any]] = []
        attempts = 0
        for element in selected:
            try:
                arguments = resolve(step.arguments, {**self._outputs, ITEM_SCOPE: element})
            except BindingError as error:
                failure = {"code": BINDING_FAILED, "message": str(error)}
                items.append({"item": element, "ok": False, "error": failure})
                continue
            outcome = await self._call(step, run, arguments)
            attempts += outcome.attempts
            if outcome.ok:
                items.append({"item": element, "ok": True, "output": outcome.output})
            else:
                error_body = outcome.error.model_dump() if outcome.error else {}
                items.append({"item": element, "ok": False, "error": error_body})

        succeeded = sum(1 for item in items if item["ok"])
        run.attempts = attempts
        run.output = {
            "items": items,
            "succeeded": succeeded,
            "failed": len(items) - succeeded,
            "truncated": len(elements) > len(selected),
        }
        if items and succeeded == 0:
            self._fail(
                run,
                StepError(
                    code=FAN_OUT_FAILED,
                    message=f"All {len(items)} calls of {step.server}.{step.tool} failed.",
                ),
            )
            return
        run.status = "completed"

    async def _call(
        self, step: PlanStep, run: StepRun, arguments: dict[str, Any]
    ) -> ToolCallOutcome:
        """Call the step's tool, publishing each retry while the call is in flight."""
        server, tool = _target(step)
        send, receive = anyio.create_memory_object_stream[dict[str, Any]](math.inf)

        def on_retry(attempt: int, error: StepError, delay: float) -> None:
            send.send_nowait(
                {
                    "step_id": step.id,
                    "attempt": attempt,
                    "error": error.model_dump(),
                    "delay_ms": round(delay * _MILLISECONDS),
                }
            )

        async def publish_retries() -> None:
            async with receive:
                async for notice in receive:
                    run.status = "retrying"
                    await self._emit("step_retrying", notice)

        async with anyio.create_task_group() as group:
            group.start_soon(publish_retries)
            try:
                outcome = await self._executor.registry.call_tool(
                    server, tool, arguments, self._context.trace, on_retry=on_retry
                )
            finally:
                send.close()
        return outcome

    async def _run_retrieval(self, step: PlanStep, run: StepRun) -> None:
        used_fallback = False
        try:
            query = as_text(resolve(step.query or "", self._outputs))
        except BindingError as error:
            if step.fallback_query is None:
                self._fail(run, StepError(code=BINDING_FAILED, message=str(error)))
                return
            query, used_fallback = step.fallback_query, True
        filters = self._resolve_filters(step)
        request = RetrievalRequest(
            query=query,
            doc_types=_string_list(filters.get("doc_types")),
            asset_classes=_string_list(filters.get("asset_classes")),
            sites=_string_list(filters.get("sites")),
            include_superseded=bool(filters.get("include_superseded", True)),
            asset_tags=_string_list(filters.get("asset_tags")) or [],
            top_k=step.top_k,
        )
        run.arguments = {
            "query": query,
            "filters": filters,
            "top_k": step.top_k,
            "used_fallback_query": used_fallback,
        }
        run.status = "running"
        await self._emit(
            "step_started", {"step_id": step.id, "attempt": 1, "arguments": run.arguments}
        )
        try:
            outcome = await self._executor.retriever.search(request)
        except Exception as error:
            # The retriever is a boundary to another subsystem. Whatever goes
            # wrong there must cost this step, not the run.
            logger.exception("retrieval_failed", step_id=step.id)
            # A ValueError is how the retriever refuses a request, for example
            # an unknown filter value, and its text says what to correct.
            reason = str(error) if isinstance(error, ValueError) else type(error).__name__
            self._fail(
                run,
                StepError(code=RETRIEVAL_FAILED, message=f"Document retrieval failed ({reason})."),
            )
            return
        run.attempts = 1
        self._result.retrievals[step.id] = outcome
        run.output = {
            "query": outcome.query,
            "confidence": outcome.confidence,
            "confidence_reason": outcome.confidence_reason,
            "used_fallback_query": used_fallback,
            "chunks": [
                {
                    "doc_id": passage.doc_id,
                    "title": passage.title,
                    "revision": passage.revision,
                    "status": passage.status,
                    "section": " > ".join(passage.section_path),
                    "citation": passage.citation,
                    "score": round(passage.fused_score, 4),
                }
                for passage in outcome.passages
            ],
            "quarantined": len(outcome.quarantined),
        }
        run.status = "completed"
        logger.info(
            "retrieval_completed",
            step_id=step.id,
            retrieval_query=outcome.query,
            retrieved_documents=[passage.doc_id for passage in outcome.passages],
            retrieval_scores=[round(passage.fused_score, 4) for passage in outcome.passages],
            confidence=outcome.confidence,
            quarantined=len(outcome.quarantined),
        )

    def _resolve_filters(self, step: PlanStep) -> dict[str, Any]:
        """Resolve each retrieval filter on its own.

        A filter bound to a step that produced nothing is left out, which
        widens the search; the filters that can be resolved still apply.
        """
        filters: dict[str, Any] = {}
        for name, value in step.filters.items():
            try:
                filters[name] = resolve(value, self._outputs)
            except BindingError:
                logger.info("retrieval_filter_dropped", step_id=step.id, filter=name)
        return filters

    # --- bookkeeping --------------------------------------------------------

    def _record(self, run: StepRun, outcome: ToolCallOutcome) -> None:
        run.attempts = outcome.attempts
        upstream_attempts = outcome.server_meta.get("attempts")
        upstream_status = outcome.server_meta.get("upstream_status")
        run.upstream_attempts = upstream_attempts if isinstance(upstream_attempts, int) else None
        run.upstream_status = upstream_status if isinstance(upstream_status, int) else None
        echoed = outcome.server_meta.get("upstream_trace_id")
        run.upstream_trace_id = echoed if isinstance(echoed, str) else None
        if outcome.ok:
            run.output = outcome.output
            run.status = "completed"
        else:
            self._fail(run, outcome.error or StepError(code="TOOL_ERROR", message="Tool failed."))

    def _fail(self, run: StepRun, error: StepError) -> None:
        run.status = "failed"
        run.error = error
        if run.upstream_status is None:
            run.upstream_status = error.upstream_status

    async def _skip(self, step: PlanStep, blocker: StepRun) -> None:
        run = self._runs[step.id]
        run.status = "skipped"
        run.skip_reason = (
            f"Step {blocker.step_id} ({blocker.tool or blocker.kind}) ended as "
            f"{blocker.status}, and this step needs its result."
        )
        await self._emit("step_skipped", {"step": run.model_dump(mode="json")})


def _target(step: PlanStep) -> tuple[str, str]:
    """Return the server and tool of a tool step.

    Raises:
        ValueError: If either is missing. Plan validation rules this out, so
            reaching it means an unvalidated plan was executed.
    """
    if step.server is None or step.tool is None:
        raise ValueError(f"step {step.id} is a tool step without server and tool")
    return step.server, step.tool


def _survives_failed_dependency(step: PlanStep) -> bool:
    """A retrieval step with a fallback query runs even when what it binds to failed."""
    return step.kind == "retrieval" and step.fallback_query is not None


def _string_list(value: Any) -> list[str] | None:
    """Normalise a filter value to a list of distinct strings, or None when unset."""
    if value is None:
        return None
    values = value if isinstance(value, list) else [value]
    distinct: list[str] = []
    for item in values:
        text = str(item)
        if text and text not in distinct:
            distinct.append(text)
    return distinct or None
