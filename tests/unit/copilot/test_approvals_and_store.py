"""Tests for the approval service and the SQLite store."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest

from copilot.approvals.service import (
    ApprovalNotFoundError,
    ApprovalService,
    ApprovalStateError,
)
from copilot.domain.approval import ApprovalRequest
from copilot.domain.evidence import EvidenceBundle
from copilot.domain.plan import PlanStep
from copilot.domain.record import RunRecord
from copilot.domain.run import StepRun
from copilot.registry.registry import ToolRegistry
from copilot.store.sqlite_store import CopilotStore
from opskit.approval import ApprovalSigner
from opskit.tracing import TraceContext
from support.toy import RECORDS, SIGNING_KEY, Script

TRACE = TraceContext(trace_id="trace-approval")
STARTED = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
STEP = PlanStep(id="s2", kind="tool", purpose="Store a note", server=RECORDS, tool="write_note")
ARGUMENTS = {"title": "Clean strainer", "body": "Differential pressure high."}
OTHER_GAP = "No supporting document was found for 'strainer'."
WAITING_GAP = f"{RECORDS}.write_note changes data and is waiting for your approval."


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = STARTED

    def __call__(self) -> datetime:
        return self.now


def run_record(
    run_id: str = "run-1", conversation_id: str = "conv-1", **changes: object
) -> RunRecord:
    fields: dict[str, object] = {
        "run_id": run_id,
        "conversation_id": conversation_id,
        "request_id": "req-1",
        "trace_id": "trace-1",
        "message": "Prepare a note",
        "mode": "offline",
        "status": "completed",
        "created_at": STARTED,
        "duration_ms": 12.0,
        "steps": [
            StepRun(
                step_id="s2",
                kind="tool",
                purpose="Store a note",
                server=RECORDS,
                tool="write_note",
                status="awaiting_approval",
                arguments=ARGUMENTS,
            )
        ],
        "evidence": EvidenceBundle(
            gaps=[OTHER_GAP, WAITING_GAP], awaiting_approval=[f"{RECORDS}.write_note"]
        ),
    }
    return RunRecord.model_validate({**fields, **changes})


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(store: CopilotStore, toy_registry: ToolRegistry, clock: Clock) -> ApprovalService:
    return ApprovalService(
        store, toy_registry, ApprovalSigner(SIGNING_KEY), ttl_seconds=300, clock=clock
    )


async def pending(service: ApprovalService, store: CopilotStore) -> str:
    approval = await service.request(
        run_id="run-1", conversation_id="conv-1", step=STEP, arguments=ARGUMENTS
    )
    await store.save_run(run_record())
    return approval.approval_id


# --- approvals --------------------------------------------------------------


@pytest.mark.anyio
async def test_request_is_stored_with_an_expiry(
    service: ApprovalService, store: CopilotStore
) -> None:
    approval = await service.request(
        run_id="run-1", conversation_id="conv-1", step=STEP, arguments=ARGUMENTS
    )

    assert approval.status == "pending"
    assert approval.created_at == STARTED
    assert approval.expires_at == STARTED + timedelta(seconds=300)
    assert approval.approval_id.startswith("apr-")
    assert await store.get_approval(approval.approval_id) == approval


@pytest.mark.anyio
async def test_request_discards_an_approval_value_among_the_arguments(
    service: ApprovalService,
) -> None:
    approval = await service.request(
        run_id="run-1",
        conversation_id="conv-1",
        step=STEP,
        arguments={**ARGUMENTS, "approval": "forged-token"},
    )

    assert approval.arguments == ARGUMENTS


@pytest.mark.anyio
async def test_approval_executes_the_write_and_updates_the_stored_trace(
    service: ApprovalService, store: CopilotStore, script: Script
) -> None:
    approval_id = await pending(service, store)

    outcome = await service.decide(approval_id, "approve", TRACE)

    assert outcome.approval.status == "executed"
    assert outcome.approval.decided_at == STARTED
    assert outcome.output == {"note_id": "N-1", "title": "Clean strainer"}
    assert outcome.error is None
    assert script.notes == ["Clean strainer"]
    stored = await store.get_run("run-1")
    assert stored is not None
    assert stored.steps[0].status == "completed"
    assert stored.steps[0].output == {"note_id": "N-1", "title": "Clean strainer"}
    assert stored.steps[0].trace_id == "trace-approval"
    assert outcome.step == stored.steps[0]
    assert outcome.gaps == [OTHER_GAP]
    assert stored.evidence.gaps == [OTHER_GAP]
    assert stored.evidence.awaiting_approval == []


@pytest.mark.anyio
async def test_rejection_writes_nothing(
    service: ApprovalService, store: CopilotStore, script: Script
) -> None:
    approval_id = await pending(service, store)

    outcome = await service.decide(approval_id, "reject", TRACE)

    assert outcome.approval.status == "rejected"
    assert script.notes == []
    stored = await store.get_run("run-1")
    assert stored is not None
    assert stored.steps[0].status == "rejected"
    rejected_gap = f"{RECORDS}.write_note was rejected and not carried out."
    assert outcome.gaps == [OTHER_GAP, rejected_gap]
    assert stored.evidence.gaps == [OTHER_GAP, rejected_gap]
    assert stored.evidence.awaiting_approval == []


@pytest.mark.anyio
async def test_a_request_can_be_decided_only_once(
    service: ApprovalService, store: CopilotStore, script: Script
) -> None:
    approval_id = await pending(service, store)
    await service.decide(approval_id, "approve", TRACE)

    with pytest.raises(ApprovalStateError, match="already executed"):
        await service.decide(approval_id, "approve", TRACE)

    assert script.notes == ["Clean strainer"]


@pytest.mark.anyio
async def test_expired_request_cannot_be_approved(
    service: ApprovalService, store: CopilotStore, script: Script, clock: Clock
) -> None:
    approval_id = await pending(service, store)
    clock.now = STARTED + timedelta(seconds=301)

    listed_before = await service.list_for_run("run-1")
    assert [item.status for item in listed_before] == ["expired"]
    stored_before = await store.get_approval(approval_id)
    assert stored_before is not None
    assert stored_before.status == "pending"

    with pytest.raises(ApprovalStateError, match="expired") as raised:
        await service.decide(approval_id, "approve", TRACE)

    assert raised.value.status == "expired"

    assert script.notes == []
    expired = await store.get_approval(approval_id)
    assert expired is not None
    assert expired.status == "expired"
    run = await store.get_run("run-1")
    assert run is not None
    assert run.steps[0].status == "skipped"
    assert run.steps[0].error is not None
    assert run.steps[0].error.code == "APPROVAL_EXPIRED"
    assert run.evidence.gaps == [
        OTHER_GAP,
        f"{RECORDS}.write_note was skipped: "
        "The approval request expired before a decision was made.",
    ]
    assert run.evidence.awaiting_approval == []


@pytest.mark.anyio
async def test_a_write_whose_result_could_not_be_recorded_is_never_sent_again(
    service: ApprovalService,
    store: CopilotStore,
    script: Script,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    approval_id = await pending(service, store)
    save_approval = store.save_approval

    async def fail_after_the_write(approval: ApprovalRequest) -> None:
        if approval.status == "executed":
            raise sqlite3.OperationalError("database is locked")
        await save_approval(approval)

    monkeypatch.setattr(store, "save_approval", fail_after_the_write)

    with pytest.raises(sqlite3.OperationalError):
        await service.decide(approval_id, "approve", TRACE)
    with pytest.raises(ApprovalStateError, match="already executing"):
        await service.decide(approval_id, "approve", TRACE)

    assert script.notes == ["Clean strainer"]
    stored = await store.get_approval(approval_id)
    assert stored is not None
    assert stored.status == "executing"


@pytest.mark.anyio
async def test_a_slow_write_does_not_hold_up_another_decision(
    service: ApprovalService, store: CopilotStore, script: Script
) -> None:
    slow_id = await pending(service, store)
    other = await service.request(
        run_id="run-1", conversation_id="conv-1", step=STEP, arguments=ARGUMENTS
    )
    script.delay_seconds = 0.4
    finished: list[str] = []

    async def approve_slow() -> None:
        await service.decide(slow_id, "approve", TRACE)
        finished.append("slow write")

    async def reject_other() -> None:
        await anyio.sleep(0.1)
        await service.decide(other.approval_id, "reject", TRACE)
        finished.append("rejection")

    async with anyio.create_task_group() as group:
        group.start_soon(approve_slow)
        group.start_soon(reject_other)

    assert finished == ["rejection", "slow write"]


@pytest.mark.anyio
async def test_unknown_request_is_reported(service: ApprovalService) -> None:
    with pytest.raises(ApprovalNotFoundError):
        await service.decide("apr-missing", "approve", TRACE)


@pytest.mark.anyio
async def test_decision_waits_until_the_run_is_stored(
    service: ApprovalService, script: Script
) -> None:
    approval = await service.request(
        run_id="run-unsaved", conversation_id="conv-1", step=STEP, arguments=ARGUMENTS
    )

    with pytest.raises(ApprovalStateError, match="still in progress"):
        await service.decide(approval.approval_id, "approve", TRACE)

    assert script.notes == []


@pytest.mark.anyio
async def test_failed_write_is_recorded_as_failed(
    service: ApprovalService, store: CopilotStore
) -> None:
    approval = await service.request(
        run_id="run-1", conversation_id="conv-1", step=STEP, arguments={"title": "x", "body": "y"}
    )
    await store.save_run(run_record())

    outcome = await service.decide(approval.approval_id, "approve", TRACE)

    assert outcome.approval.status == "failed"
    assert outcome.error is not None
    assert outcome.error.code == "INVALID_ARGUMENT"
    stored = await store.get_run("run-1")
    assert stored is not None
    assert stored.steps[0].status == "failed"


@pytest.mark.anyio
async def test_approval_signed_with_the_wrong_key_is_refused_by_the_server(
    store: CopilotStore, toy_registry: ToolRegistry, script: Script
) -> None:
    service = ApprovalService(
        store, toy_registry, ApprovalSigner("a-different-signing-key-9999"), ttl_seconds=300
    )
    approval_id = await pending(service, store)

    outcome = await service.decide(approval_id, "approve", TRACE)

    assert outcome.error is not None
    assert outcome.error.code == "APPROVAL_INVALID"
    assert script.notes == []


@pytest.mark.anyio
async def test_approval_without_a_signing_key_fails_clearly(
    store: CopilotStore, toy_registry: ToolRegistry, script: Script
) -> None:
    service = ApprovalService(store, toy_registry, None, ttl_seconds=300)
    approval_id = await pending(service, store)

    outcome = await service.decide(approval_id, "approve", TRACE)

    assert outcome.approval.status == "failed"
    assert outcome.error is not None
    assert outcome.error.code == "APPROVAL_NOT_CONFIGURED"
    assert script.notes == []
    assert outcome.gaps is not None
    assert outcome.gaps[0] == OTHER_GAP
    assert outcome.gaps[1].startswith(f"{RECORDS}.write_note failed (APPROVAL_NOT_CONFIGURED)")


# --- store ------------------------------------------------------------------


@pytest.mark.anyio
async def test_runs_are_listed_per_conversation_in_order(store: CopilotStore) -> None:
    await store.save_run(run_record("run-b", created_at=STARTED + timedelta(minutes=2)))
    await store.save_run(run_record("run-a", created_at=STARTED))
    await store.save_run(run_record("run-x", conversation_id="conv-2"))

    listed = await store.list_runs("conv-1")

    assert [record.run_id for record in listed] == ["run-a", "run-b"]
    assert await store.list_runs("conv-none") == []
    assert await store.get_run("run-missing") is None
    assert await store.get_approval("apr-missing") is None


@pytest.mark.anyio
async def test_saving_a_run_again_replaces_it(store: CopilotStore) -> None:
    await store.save_run(run_record())
    await store.save_run(run_record(status="partial", message="Changed"))

    stored = await store.get_run("run-1")

    assert stored is not None
    assert (stored.status, stored.message) == ("partial", "Changed")
    assert len(await store.list_runs("conv-1")) == 1


@pytest.mark.anyio
async def test_runs_survive_reopening_a_file_database(tmp_path: Path) -> None:
    path = str(tmp_path / "nested" / "copilot.sqlite3")
    first = CopilotStore(path)
    await first.save_run(run_record())
    first.close()

    second = CopilotStore(path)
    stored = await second.get_run("run-1")
    second.close()

    assert stored == run_record()
