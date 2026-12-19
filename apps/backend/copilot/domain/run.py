"""The record of one executed plan step, and of a whole run."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from copilot.domain.plan import StepKind

type StepStatus = Literal[
    "pending",
    "running",
    "retrying",
    "completed",
    "failed",
    "skipped",
    "awaiting_approval",
    "rejected",
]
type RunStatus = Literal["completed", "partial", "clarification", "failed"]

TERMINAL_STATUSES: frozenset[str] = frozenset(
    {"completed", "failed", "skipped", "awaiting_approval", "rejected"}
)


class StepError(BaseModel):
    """Why a step failed."""

    code: str
    message: str
    retryable: bool = False
    upstream_status: int | None = None
    details: list[dict[str, Any]] | None = None


class StepRun(BaseModel):
    """Everything observed about one step: inputs, outcome, timing and trace."""

    step_id: str
    kind: StepKind
    purpose: str
    server: str | None = None
    tool: str | None = None
    depends_on: list[str] = Field(default_factory=list)
    status: StepStatus = "pending"
    arguments: dict[str, Any] | None = Field(
        default=None, description="Arguments after bindings were resolved."
    )
    output: Any = Field(default=None, description="Structured result of the step.")
    error: StepError | None = None
    attempts: int = Field(default=0, description="Calls made from the copilot to the server.")
    upstream_attempts: int | None = Field(
        default=None, description="Calls made from the server to its source system."
    )
    upstream_status: int | None = None
    upstream_trace_id: str | None = Field(
        default=None,
        description="Trace identifier echoed by the source system, which shows that the "
        "trace reached it.",
    )
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: float | None = None
    trace_id: str | None = None
    evidence_id: str | None = Field(
        default=None, description="Identifier under which the answer cites this step."
    )
    skip_reason: str | None = None
    approval_id: str | None = None
