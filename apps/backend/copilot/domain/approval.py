"""A pending decision about a write operation."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

type ApprovalStatus = Literal["pending", "executed", "rejected", "failed", "expired"]
type ApprovalDecision = Literal["approve", "reject"]


class ApprovalRequest(BaseModel):
    """One write call waiting for, or resolved by, a human decision."""

    approval_id: str
    run_id: str
    conversation_id: str
    step_id: str
    server: str
    tool: str
    arguments: dict[str, Any]
    summary: str
    status: ApprovalStatus = "pending"
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None = None
