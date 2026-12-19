"""Records of the maintenance management system."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

type WorkType = Literal["corrective", "preventive", "predictive", "inspection"]
type WorkPriority = Literal["emergency", "high", "medium", "low"]
type WorkStatus = Literal["open", "in_progress", "on_hold", "completed", "cancelled"]
type TaskState = Literal["overdue", "due_soon", "on_schedule"]

OPEN_STATUSES: tuple[WorkStatus, ...] = ("open", "in_progress", "on_hold")


class WorkOrderTotals(BaseModel):
    """Figures over every work order of an asset in a period, not only one page of them."""

    total: int
    open: int
    completed: int
    corrective: int
    downtime_hours: float
    last_completed_at: datetime | None


class MaintainedAsset(BaseModel):
    """An asset as registered in the maintenance system."""

    asset_tag: str
    asset_name: str
    site: str
    unit: str


class WorkOrder(BaseModel):
    """One work order."""

    work_order_id: str
    asset_tag: str
    asset_name: str
    title: str
    description: str
    work_type: WorkType
    priority: WorkPriority
    status: WorkStatus
    requested_by: str
    assigned_to: str | None
    created_at: datetime
    scheduled_for: datetime | None
    completed_at: datetime | None
    findings: str | None = Field(description="What the technician found.")
    actions_taken: str | None = Field(description="What the technician did.")
    downtime_hours: float | None
    source_alarm_id: str | None = Field(description="Alarm that triggered the work order, if any.")


class NewWorkOrder(BaseModel):
    """The fields a requester supplies for a new work order."""

    asset_tag: str
    title: str
    description: str
    work_type: WorkType
    priority: WorkPriority
    requested_by: str
    source_alarm_id: str | None = None


class PreventiveTask(BaseModel):
    """A recurring maintenance task and where it stands against its schedule."""

    task_id: str
    asset_tag: str
    task_name: str
    interval_days: int
    last_completed_at: datetime | None
    next_due_at: datetime
    state: TaskState
    days_overdue: int = Field(description="Days past the due date; 0 when not overdue.")
