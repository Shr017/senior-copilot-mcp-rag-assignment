"""Events published while a run progresses.

The GUI builds its execution view from these events alone, in the order they
arrive. Each event carries a sequence number so that ordering survives any
transport.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

type EventType = Literal[
    "run_started",
    "plan_created",
    "clarification_requested",
    "step_started",
    "step_retrying",
    "step_completed",
    "step_failed",
    "step_skipped",
    "approval_required",
    "evidence_ready",
    "answer_completed",
    "run_completed",
    "run_failed",
]


class RunEvent(BaseModel):
    """One state change of a run."""

    type: EventType
    run_id: str
    sequence: int
    timestamp: datetime
    data: dict[str, Any] = Field(default_factory=dict)
