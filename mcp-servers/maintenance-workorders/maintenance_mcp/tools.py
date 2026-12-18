"""The tools of the maintenance-workorders MCP server.

Four tools read. One tool writes, and it is marked as requiring approval, so
the toolkit refuses it unless the call carries a valid signed approval.
"""

from collections.abc import Callable
from typing import Any

import anyio

from connectors.maintenance_db.errors import (
    MaintenanceDbError,
    MaintenanceDbUnavailableError,
    UnknownAssetError,
    UnknownWorkOrderError,
)
from connectors.maintenance_db.models import NewWorkOrder, WorkOrder
from connectors.maintenance_db.repository import MaintenanceRepository
from maintenance_mcp.models import (
    DraftWorkOrderOutput,
    MaintenanceHistoryInput,
    MaintenanceHistoryOutput,
    MaintenanceSummary,
    SearchWorkOrdersInput,
    SearchWorkOrdersOutput,
    WorkOrderDraft,
    WorkOrderFields,
    WorkOrderReference,
)
from opskit.errors import ErrorCode, ToolError
from opskit.mcpkit import ToolCall, ToolSpec

_DUPLICATE_WARNING = (
    "{count} unfinished work order(s) already exist on {tag}. Check them before creating another."
)


def to_tool_error(error: MaintenanceDbError) -> ToolError:
    """Return the tool error that represents a maintenance database failure."""
    if isinstance(error, UnknownAssetError | UnknownWorkOrderError):
        return ToolError(ErrorCode.NOT_FOUND, str(error))
    if isinstance(error, MaintenanceDbUnavailableError):
        return ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, str(error))
    return ToolError(ErrorCode.UPSTREAM_ERROR, "The maintenance system reported an error.")


class MaintenanceTools:
    """Handlers for every maintenance tool, bound to one repository."""

    def __init__(self, repository: MaintenanceRepository) -> None:
        self._repository = repository

    # --- handlers -----------------------------------------------------------

    async def get_maintenance_history(
        self, arguments: MaintenanceHistoryInput, _call: ToolCall
    ) -> MaintenanceHistoryOutput:
        """Return work orders, preventive tasks and summary figures for one asset."""

        def read() -> MaintenanceHistoryOutput:
            asset = self._repository.get_asset(arguments.asset_tag)
            work_orders, total = self._repository.search_work_orders(
                asset_tag=arguments.asset_tag,
                created_from=arguments.since,
                created_until=arguments.until,
                limit=arguments.limit,
            )
            tasks = self._repository.get_preventive_tasks(arguments.asset_tag)
            completed = [order for order in work_orders if order.status == "completed"]
            finished_times = [order.completed_at for order in completed if order.completed_at]
            return MaintenanceHistoryOutput(
                asset=asset,
                work_orders=work_orders,
                preventive_tasks=sorted(tasks, key=lambda task: -task.days_overdue),
                summary=MaintenanceSummary(
                    total_work_orders=total,
                    open_work_orders=sum(
                        order.status in ("open", "in_progress", "on_hold") for order in work_orders
                    ),
                    completed_work_orders=len(completed),
                    corrective_work_orders=sum(
                        order.work_type == "corrective" for order in work_orders
                    ),
                    total_downtime_hours=round(
                        sum(order.downtime_hours or 0.0 for order in work_orders), 2
                    ),
                    last_completed_at=max(finished_times, default=None),
                    overdue_preventive_tasks=sum(task.state == "overdue" for task in tasks),
                ),
            )

        return await _in_thread(read)

    async def search_work_orders(
        self, arguments: SearchWorkOrdersInput, _call: ToolCall
    ) -> SearchWorkOrdersOutput:
        """Return work orders matching the filters."""

        def read() -> SearchWorkOrdersOutput:
            work_orders, total = self._repository.search_work_orders(
                asset_tag=arguments.asset_tag,
                statuses=arguments.status,
                priorities=arguments.priority,
                work_types=arguments.work_type,
                text=arguments.text,
                created_from=arguments.created_from,
                created_until=arguments.created_until,
                sort_by=arguments.sort_by,
                sort_order=arguments.sort_order,
                limit=arguments.limit,
                offset=arguments.offset,
            )
            return SearchWorkOrdersOutput(
                work_orders=work_orders,
                total=total,
                limit=arguments.limit,
                offset=arguments.offset,
                has_more=arguments.offset + len(work_orders) < total,
            )

        return await _in_thread(read)

    async def get_work_order(self, arguments: WorkOrderReference, _call: ToolCall) -> WorkOrder:
        """Return one work order."""
        return await _in_thread(lambda: self._repository.get_work_order(arguments.work_order_id))

    async def draft_work_order(
        self, arguments: WorkOrderFields, _call: ToolCall
    ) -> DraftWorkOrderOutput:
        """Validate a work order request and show it without storing anything."""

        def read() -> DraftWorkOrderOutput:
            asset = self._repository.get_asset(arguments.asset_tag)
            unfinished = self._repository.find_open_work_orders(arguments.asset_tag)
            warnings = (
                [_DUPLICATE_WARNING.format(count=len(unfinished), tag=asset.asset_tag)]
                if unfinished
                else []
            )
            return DraftWorkOrderOutput(
                draft=WorkOrderDraft(**arguments.model_dump(), asset_name=asset.asset_name),
                open_work_orders_on_asset=unfinished,
                warnings=warnings,
            )

        return await _in_thread(read)

    async def create_work_order(self, arguments: WorkOrderFields, _call: ToolCall) -> WorkOrder:
        """Store a new work order. Reached only with a verified approval."""
        new = NewWorkOrder(**arguments.model_dump())
        return await _in_thread(lambda: self._repository.create_work_order(new))

    # --- catalogue ----------------------------------------------------------

    def specs(self) -> list[ToolSpec[Any, Any]]:
        """Return the tool specifications in the order they are listed to clients."""
        return [
            ToolSpec(
                name="get_maintenance_history",
                title="Get Maintenance History",
                description=(
                    "Read the maintenance history of one asset by its plant tag (for example "
                    "'BFP-101', the 'tag' returned by search_assets): past and open work "
                    "orders with findings and actions taken, preventive tasks with their due "
                    "dates and whether they are overdue, and summary figures. Use it to find "
                    "what was done before and what is outstanding when investigating alarms."
                ),
                input_model=MaintenanceHistoryInput,
                output_model=MaintenanceHistoryOutput,
                handler=self.get_maintenance_history,
            ),
            ToolSpec(
                name="search_work_orders",
                title="Search Work Orders",
                description=(
                    "Search work orders across all assets by asset tag, status, priority, "
                    "work type, creation date or words in the text. Use it to find open work "
                    "or earlier work on a similar problem."
                ),
                input_model=SearchWorkOrdersInput,
                output_model=SearchWorkOrdersOutput,
                handler=self.search_work_orders,
            ),
            ToolSpec(
                name="get_work_order",
                title="Get Work Order",
                description="Read one work order by its identifier, e.g. 'WO-2026-0231'.",
                input_model=WorkOrderReference,
                output_model=WorkOrder,
                handler=self.get_work_order,
            ),
            ToolSpec(
                name="draft_work_order",
                title="Draft Work Order",
                description=(
                    "Prepare a work order without storing it. Validates the fields, confirms "
                    "the asset exists, and lists unfinished work orders on the same asset so "
                    "duplicates can be avoided. Use it whenever a user asks to prepare or "
                    "propose maintenance work."
                ),
                input_model=WorkOrderFields,
                output_model=DraftWorkOrderOutput,
                handler=self.draft_work_order,
            ),
            ToolSpec(
                name="create_work_order",
                title="Create Work Order",
                description=(
                    "Store a new work order in the maintenance system. This changes data and "
                    "requires an explicit human approval; without a valid approval token the "
                    "call is refused. Draft the work order first with draft_work_order."
                ),
                input_model=WorkOrderFields,
                output_model=WorkOrder,
                handler=self.create_work_order,
                read_only=False,
                requires_approval=True,
                idempotent=False,
            ),
        ]


async def _in_thread[ResultT](operation: Callable[[], ResultT]) -> ResultT:
    """Run a blocking repository call in a worker thread and translate its failure."""
    try:
        return await anyio.to_thread.run_sync(operation)
    except MaintenanceDbError as error:
        raise to_tool_error(error) from error
