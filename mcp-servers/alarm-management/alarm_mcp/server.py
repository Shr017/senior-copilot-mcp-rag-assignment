"""Assembly of the alarm-management MCP server."""

from alarm_mcp import SERVER_NAME, SERVER_VERSION
from alarm_mcp.settings import AlarmMcpSettings
from alarm_mcp.tools import AlarmTools
from connectors.alarm_api.client import AlarmApiClient
from opskit.mcpkit import McpToolServer
from opskit.retry import RetryPolicy

INSTRUCTIONS = (
    "Read-only access to the plant Alarm Management system: assets, alarm records, "
    "summaries, trends, correlation, flood analysis, rationalization candidates, priority "
    "scoring, operator recommendations and KPI calculations. Resolve an asset with "
    "search_assets before calling tools that need an asset_id. All timestamps are ISO 8601 UTC."
)


def build_api_client(settings: AlarmMcpSettings) -> AlarmApiClient:
    """Create the Alarm API client described by ``settings``."""
    return AlarmApiClient(
        base_url=settings.alarm_api_base_url,
        token=settings.alarm_api_token.get_secret_value(),
        client_id=settings.alarm_api_client_id,
        timeout_seconds=settings.alarm_api_timeout_seconds,
        retry_policy=RetryPolicy(
            max_attempts=settings.alarm_api_max_attempts,
            base_delay_seconds=settings.alarm_api_retry_base_delay_seconds,
        ),
    )


def build_server(client: AlarmApiClient) -> McpToolServer:
    """Create the MCP server whose tools call the Alarm API through ``client``."""
    return McpToolServer(SERVER_NAME, SERVER_VERSION, INSTRUCTIONS, AlarmTools(client).specs())
