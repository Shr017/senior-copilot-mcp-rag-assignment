"""Assembly of the maintenance-workorders MCP server."""

from connectors.maintenance_db.repository import MaintenanceRepository
from maintenance_mcp import SERVER_NAME, SERVER_VERSION
from maintenance_mcp.settings import MaintenanceMcpSettings
from maintenance_mcp.tools import MaintenanceTools
from opskit.approval import ApprovalSigner, InMemoryNonceStore
from opskit.mcpkit import ApprovalGate, McpToolServer
from opskit.timeutil import utc_now

INSTRUCTIONS = (
    "Access to the plant maintenance management system. Assets are identified by their plant "
    "tag, for example 'BFP-101'. Reading history and drafting work orders is always allowed. "
    "Creating a work order changes data and needs a signed human approval."
)


def build_repository(settings: MaintenanceMcpSettings) -> MaintenanceRepository:
    """Open the maintenance database described by ``settings``.

    With the reference time set to ``now`` the repository reads the clock on
    every use, so a server that runs for weeks keeps reporting what is overdue
    today. With a fixed reference time it stands still at that moment.
    """
    return MaintenanceRepository(
        settings.database_path,
        settings.resolved_reference_time(),
        clock=utc_now if settings.follows_wall_clock() else None,
    )


def build_server(repository: MaintenanceRepository, approval_signing_key: str) -> McpToolServer:
    """Create the MCP server over ``repository``.

    Raises:
        ValueError: If the approval signing key is missing or too short. The
            server must not start in a state where writes cannot be verified.
    """
    gate = ApprovalGate(ApprovalSigner(approval_signing_key), InMemoryNonceStore())
    return McpToolServer(
        SERVER_NAME, SERVER_VERSION, INSTRUCTIONS, MaintenanceTools(repository).specs(), gate
    )
