"""Input and output contracts of the maintenance-workorders tools."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from connectors.maintenance_db.models import (
    MaintainedAsset,
    PreventiveTask,
    WorkOrder,
    WorkPriority,
    WorkStatus,
    WorkType,
)
from opskit.timeutil import UtcDatetime

MAX_RESULTS = 100
REQUESTER = "operations-copilot"


class RequestModel(BaseModel):
    """Base for tool inputs: unknown fields are an error, text is trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MaintenanceHistoryInput(RequestModel):
    """Ask for the maintenance history of one asset."""

    asset_tag: str = Field(
        min_length=1,
        max_length=40,
        description="Plant tag of the asset, e.g. 'BFP-101'. Returned by search_assets as 'tag'.",
    )
    since: UtcDatetime | None = Field(
        default=None, description="Only work orders created at or after this time."
    )
    until: UtcDatetime | None = Field(
        default=None, description="Only work orders created before this time."
    )
    limit: int = Field(default=20, ge=1, le=MAX_RESULTS, description="Maximum work orders.")


class MaintenanceSummary(BaseModel):
    """Figures over every work order of the asset in the period.

    They do not depend on ``limit``: the list of work orders may be shorter
    than the history these figures describe.
    """

    total_work_orders: int
    returned_work_orders: int = Field(description="Work orders listed in this result.")
    open_work_orders: int
    completed_work_orders: int
    corrective_work_orders: int
    total_downtime_hours: float
    last_completed_at: datetime | None
    overdue_preventive_tasks: int


class MaintenanceHistoryOutput(BaseModel):
    """Work orders and preventive tasks of one asset."""

    asset: MaintainedAsset
    work_orders: list[WorkOrder] = Field(description="Newest first.")
    preventive_tasks: list[PreventiveTask] = Field(description="Most overdue first.")
    summary: MaintenanceSummary


class SearchWorkOrdersInput(RequestModel):
    """Filter work orders across assets."""

    asset_tag: str | None = Field(default=None, max_length=40, description="Only this asset.")
    status: list[WorkStatus] | None = Field(default=None, description="Only these statuses.")
    priority: list[WorkPriority] | None = Field(default=None, description="Only these priorities.")
    work_type: list[WorkType] | None = Field(default=None, description="Only these work types.")
    text: str | None = Field(
        default=None,
        max_length=200,
        description="Words to find in title, description, findings or actions taken.",
    )
    created_from: UtcDatetime | None = Field(default=None, description="Created at or after.")
    created_until: UtcDatetime | None = Field(default=None, description="Created before.")
    sort_by: Literal["created_at", "completed_at", "priority", "status"] = Field(
        default="created_at", description="Field to sort by."
    )
    sort_order: Literal["asc", "desc"] = Field(default="desc", description="Sort direction.")
    limit: int = Field(default=20, ge=1, le=MAX_RESULTS, description="Maximum work orders.")
    offset: int = Field(default=0, ge=0, description="Number of matches to skip.")


class SearchWorkOrdersOutput(BaseModel):
    """Work orders matching a search."""

    work_orders: list[WorkOrder]
    total: int
    limit: int
    offset: int
    has_more: bool


class WorkOrderReference(RequestModel):
    """Identify one work order."""

    work_order_id: str = Field(
        min_length=1, max_length=40, description="Work order identifier, e.g. 'WO-2026-0231'."
    )


class WorkOrderFields(RequestModel):
    """What a requester states when asking for work to be done."""

    asset_tag: str = Field(min_length=1, max_length=40, description="Plant tag of the asset.")
    title: str = Field(min_length=5, max_length=150, description="One-line summary of the work.")
    description: str = Field(
        min_length=10,
        max_length=4000,
        description="What is wrong, the evidence, and what is requested.",
    )
    work_type: WorkType = Field(description="Kind of work.")
    priority: WorkPriority = Field(description="Urgency of the work.")
    requested_by: str = Field(
        default=REQUESTER, min_length=1, max_length=80, description="Who is asking."
    )
    source_alarm_id: str | None = Field(
        default=None, max_length=40, description="Alarm that prompted the request, if any."
    )


class WorkOrderDraft(WorkOrderFields):
    """A work order as it would be stored, before anything is written."""

    asset_name: str


class DraftWorkOrderOutput(BaseModel):
    """A validated draft together with what the requester should know first."""

    draft: WorkOrderDraft
    open_work_orders_on_asset: list[WorkOrder] = Field(
        description="Unfinished work orders on the same asset; check them for duplicates."
    )
    warnings: list[str]
    stored: Literal[False] = Field(
        default=False, description="Always false: drafting never writes to the system."
    )
