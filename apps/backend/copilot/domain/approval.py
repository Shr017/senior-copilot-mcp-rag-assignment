"""A pending decision about a write operation."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

# "executing" is recorded before the write is sent. A request that stays in
# that state was interrupted between sending the write and recording its
# result; it is never sent again automatically.
type ApprovalStatus = Literal["pending", "executing", "executed", "rejected", "failed", "expired"]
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
