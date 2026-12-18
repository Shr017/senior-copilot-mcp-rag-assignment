"""Exceptions raised by the maintenance database repository."""


class MaintenanceDbError(Exception):
    """Base class for failures of the maintenance database."""


class UnknownAssetError(MaintenanceDbError):
    """No asset with the given tag exists in the maintenance system."""

    def __init__(self, asset_tag: str) -> None:
        super().__init__(f"No asset with tag {asset_tag!r} exists in the maintenance system.")
        self.asset_tag = asset_tag


class UnknownWorkOrderError(MaintenanceDbError):
    """No work order with the given identifier exists."""

    def __init__(self, work_order_id: str) -> None:
        super().__init__(f"Work order {work_order_id!r} does not exist.")
        self.work_order_id = work_order_id


class MaintenanceDbUnavailableError(MaintenanceDbError):
    """The database could not be opened or queried."""
