"""Fixtures shared by the copilot unit tests."""

from collections.abc import Iterator

import anyio
import pytest

from copilot.approvals.service import ApprovalService
from copilot.execution.executor import PlanExecutor, RunContext
from copilot.planning.validator import PlanValidator
from copilot.registry.registry import ToolRegistry
from copilot.store.sqlite_store import IN_MEMORY, CopilotStore
from opskit.approval import ApprovalSigner
from opskit.retry import RetryPolicy
from opskit.tracing import TraceContext
from support.events import EventLog
from support.mcp import config_for, in_process_factory
from support.toy import PLANT, RECORDS, SIGNING_KEY, Script, ScriptedRetriever, build_toy_servers


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def toy_registry(script: Script) -> ToolRegistry:
    async def no_sleep(_seconds: float) -> None:
        return None

    registry = ToolRegistry(
        [config_for(PLANT), config_for(RECORDS)],
        client_factory=in_process_factory(build_toy_servers(script)),
        retry_policy=RetryPolicy(max_attempts=3, base_delay_seconds=0.01, jitter_ratio=0.0),
        sleep=no_sleep,
    )
    anyio.run(registry.refresh)
    return registry


@pytest.fixture
def store() -> Iterator[CopilotStore]:
    copilot_store = CopilotStore(IN_MEMORY)
    yield copilot_store
    copilot_store.close()


@pytest.fixture
def retriever() -> ScriptedRetriever:
    return ScriptedRetriever()


@pytest.fixture
def approvals(store: CopilotStore, toy_registry: ToolRegistry) -> ApprovalService:
    return ApprovalService(store, toy_registry, ApprovalSigner(SIGNING_KEY), ttl_seconds=300)


@pytest.fixture
def executor(
    toy_registry: ToolRegistry, retriever: ScriptedRetriever, approvals: ApprovalService
) -> PlanExecutor:
    return PlanExecutor(toy_registry, retriever, approvals, max_parallel_steps=4, max_fan_out=3)


@pytest.fixture
def toy_validator(toy_registry: ToolRegistry) -> PlanValidator:
    return PlanValidator(toy_registry, max_steps=12, max_fan_out=3)


@pytest.fixture
def run_context() -> RunContext:
    return RunContext(
        run_id="run-1",
        conversation_id="conv-1",
        trace=TraceContext(trace_id="trace-run-1", request_id="req-1", conversation_id="conv-1"),
    )


@pytest.fixture
def events() -> EventLog:
    return EventLog()
