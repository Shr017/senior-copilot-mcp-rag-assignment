"""The stored record of one run and the memory carried between turns."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from copilot.domain.answer import Answer
from copilot.domain.evidence import EvidenceBundle
from copilot.domain.plan import Plan, PlanTimeRange
from copilot.domain.run import RunStatus, StepRun


class AssetMemory(BaseModel):
    """The asset a conversation is about."""

    asset_id: str
    asset_name: str
    tag: str
    asset_type: str
    site: str
    unit: str


class TurnMemory(BaseModel):
    """What a later turn may reuse from this one."""

    intent: str
    asset: AssetMemory | None = None
    time_range: PlanTimeRange | None = None


class RunFailure(BaseModel):
    """Why a run ended as failed."""

    code: str
    message: str


class RunRecord(BaseModel):
    """Everything about one run: request, plan, trace, evidence and answer."""

    run_id: str
    conversation_id: str
    request_id: str
    trace_id: str
    message: str
    mode: str
    status: RunStatus
    created_at: datetime
    duration_ms: float
    plan: Plan | None = None
    steps: list[StepRun] = Field(default_factory=list)
    evidence: EvidenceBundle = Field(default_factory=EvidenceBundle)
    answer: Answer | None = None
    clarification: dict[str, Any] | None = None
    memory: TurnMemory | None = None
    error: RunFailure | None = Field(
        default=None, description="Set when the orchestration itself failed."
    )


class ConversationContext(BaseModel):
    """What the planner knows about the conversation so far."""

    conversation_id: str
    turn_count: int = 0
    memory: TurnMemory | None = None
    last_run: RunRecord | None = None
    recent_runs: list[RunRecord] = Field(
        default_factory=list,
        description="The latest answered runs, oldest first. A draft made a few turns "
        "ago can still be found here.",
    )
