"""The tools of the alarm-management MCP server.

Each tool wraps exactly one operation of the Alarm Management API, with one
exception: ``get_alarms`` can follow pagination on the caller's behalf. The
descriptions are written for a planner that picks tools by reading them, so
each says what the tool is for and which output fields feed later steps.
"""

from collections.abc import Awaitable
from typing import Any

from alarm_mcp.error_mapping import to_tool_error
from alarm_mcp.models import GetAlarmsInput, GetAlarmsOutput, NoArguments
from connectors.alarm_api.client import AlarmApiClient, ApiResponse
from connectors.alarm_api.errors import AlarmApiError
from connectors.alarm_api.request_models import (
    AlarmCorrelationRequest,
    AlarmListRequest,
    AlarmReference,
    AlarmSummaryRequest,
    AlarmTrendsRequest,
    AssetReference,
    AssetSearchRequest,
    ExecuteCalculationRequest,
    FloodAnalysisRequest,
    GenerateCalculationRequest,
    OperatorRecommendationsRequest,
    RationalizationRequest,
)
from connectors.alarm_api.response_models import (
    AlarmCorrelation,
    AlarmDetails,
    AlarmSummary,
    AlarmTrends,
    AssetMetadata,
    AssetSearchResult,
    CalculationResult,
    FloodAnalysis,
    GeneratedCalculation,
    KpiDefinitions,
    OperatorRecommendations,
    PriorityScore,
    RationalizationCandidates,
    SystemStatus,
)
from opskit.mcpkit import ToolCall, ToolSpec


class AlarmTools:
    """Handlers for every alarm-management tool, bound to one API client."""

    def __init__(self, client: AlarmApiClient) -> None:
        self._client = client

    # --- handlers -----------------------------------------------------------

    async def get_system_status(self, _arguments: NoArguments, call: ToolCall) -> SystemStatus:
        """Report the source system's health, clock and data window."""
        return await self._invoke(call, self._client.get_system_status(call.trace))

    async def search_assets(
        self, arguments: AssetSearchRequest, call: ToolCall
    ) -> AssetSearchResult:
        """Resolve a name, tag or type to assets."""
        return await self._invoke(call, self._client.search_assets(arguments, call.trace))

    async def get_asset_metadata(self, arguments: AssetReference, call: ToolCall) -> AssetMetadata:
        """Read the engineering data of one asset."""
        return await self._invoke(
            call, self._client.get_asset_metadata(arguments.asset_id, call.trace)
        )

    async def get_alarms(self, arguments: GetAlarmsInput, call: ToolCall) -> GetAlarmsOutput:
        """List alarms, one page or all pages up to a cap."""
        filters = AlarmListRequest.model_validate(
            arguments.model_dump(exclude={"fetch_all_pages", "max_items"})
        )
        if arguments.fetch_all_pages:
            collection = await self._invoke(
                call,
                self._client.get_all_alarms(filters, call.trace, max_items=arguments.max_items),
            )
            return GetAlarmsOutput(
                alarms=collection.alarms,
                returned=len(collection.alarms),
                total_items=collection.total_items,
                page=1,
                pages_fetched=collection.pages_fetched,
                has_more=collection.truncated,
            )
        page = await self._invoke(call, self._client.get_alarms(filters, call.trace))
        return GetAlarmsOutput(
            alarms=page.data,
            returned=len(page.data),
            total_items=page.pagination.total_items,
            page=page.pagination.page,
            pages_fetched=1,
            has_more=page.pagination.has_next,
        )

    async def get_alarm_details(self, arguments: AlarmReference, call: ToolCall) -> AlarmDetails:
        """Read one alarm with its recent recurrence."""
        return await self._invoke(call, self._client.get_alarm(arguments.alarm_id, call.trace))

    async def get_alarm_summary(
        self, arguments: AlarmSummaryRequest, call: ToolCall
    ) -> AlarmSummary:
        """Aggregate alarms into groups with KPIs."""
        return await self._invoke(call, self._client.summarize_alarms(arguments, call.trace))

    async def get_alarm_trends(self, arguments: AlarmTrendsRequest, call: ToolCall) -> AlarmTrends:
        """Compute bucketed metrics over time."""
        return await self._invoke(call, self._client.get_alarm_trends(arguments, call.trace))

    async def analyze_alarm_correlation(
        self, arguments: AlarmCorrelationRequest, call: ToolCall
    ) -> AlarmCorrelation:
        """Find alarms that tend to follow one another."""
        return await self._invoke(call, self._client.correlate_alarms(arguments, call.trace))

    async def analyze_alarm_flood(
        self, arguments: FloodAnalysisRequest, call: ToolCall
    ) -> FloodAnalysis:
        """Detect alarm floods."""
        return await self._invoke(call, self._client.analyze_flood(arguments, call.trace))

    async def get_rationalization_candidates(
        self, arguments: RationalizationRequest, call: ToolCall
    ) -> RationalizationCandidates:
        """List recurring, stale and chattering alarms."""
        return await self._invoke(
            call, self._client.get_rationalization_candidates(arguments, call.trace)
        )

    async def score_alarm_priority(
        self, arguments: AlarmReference, call: ToolCall
    ) -> PriorityScore:
        """Compute the priority score of one alarm."""
        return await self._invoke(call, self._client.score_priority(arguments.alarm_id, call.trace))

    async def get_operator_recommendations(
        self, arguments: OperatorRecommendationsRequest, call: ToolCall
    ) -> OperatorRecommendations:
        """Read recommended operator actions for one alarm."""
        return await self._invoke(
            call, self._client.get_operator_recommendations(arguments, call.trace)
        )

    async def generate_kpi_calculation(
        self, arguments: GenerateCalculationRequest, call: ToolCall
    ) -> GeneratedCalculation:
        """Register a KPI calculation."""
        return await self._invoke(call, self._client.generate_calculation(arguments, call.trace))

    async def execute_kpi_calculation(
        self, arguments: ExecuteCalculationRequest, call: ToolCall
    ) -> CalculationResult:
        """Run a registered KPI calculation."""
        return await self._invoke(call, self._client.execute_calculation(arguments, call.trace))

    async def get_kpi_definitions(self, _arguments: NoArguments, call: ToolCall) -> KpiDefinitions:
        """Read the KPI catalogue."""
        return await self._invoke(call, self._client.get_kpi_definitions(call.trace))

    # --- shared -------------------------------------------------------------

    async def _invoke[ModelT](
        self, call: ToolCall, operation: Awaitable[ApiResponse[ModelT]]
    ) -> ModelT:
        """Await one API call, record how it went, and translate its failure."""
        try:
            response = await operation
        except AlarmApiError as error:
            raise to_tool_error(error) from error
        call.upstream_status = response.status_code
        call.attempts = response.attempts
        # The trace identifier echoed by the Alarm API proves the trace
        # headers arrived there; it is reported with the result metadata.
        call.notes["upstream_trace_id"] = response.trace_id
        return response.data

    # --- catalogue ----------------------------------------------------------

    def specs(self) -> list[ToolSpec[Any, Any]]:
        """Return the tool specifications in the order they are listed to clients."""
        return [
            ToolSpec(
                name="get_system_status",
                title="Get Alarm System Status",
                description=(
                    "Check that the Alarm Management system is reachable and read its clock. "
                    "Returns reference_time, the system's notion of 'now', and data_window, the "
                    "period for which alarm history exists. Call this first to turn relative "
                    "periods such as 'the last 90 days' into absolute start and end times."
                ),
                input_model=NoArguments,
                output_model=SystemStatus,
                handler=self.get_system_status,
            ),
            ToolSpec(
                name="search_assets",
                title="Search Assets",
                description=(
                    "Find plant assets by name, tag or type, for example 'Boiler Feed Pump 101', "
                    "'BFP-101' or 'compressor'. Use it to resolve an asset mentioned by a user "
                    "into its asset_id. Returns results ordered best match first; each has "
                    "asset_id (needed by the alarm tools), tag (needed by the maintenance "
                    "tools), asset_type, site, unit and criticality."
                ),
                input_model=AssetSearchRequest,
                output_model=AssetSearchResult,
                handler=self.search_assets,
            ),
            ToolSpec(
                name="get_asset_metadata",
                title="Get Asset Metadata",
                description=(
                    "Read the engineering data of one asset: manufacturer, model, design "
                    "limits, configured alarm setpoints, related assets and maintenance "
                    "strategy. Use it to compare alarm values with limits and to find "
                    "upstream or standby equipment."
                ),
                input_model=AssetReference,
                output_model=AssetMetadata,
                handler=self.get_asset_metadata,
            ),
            ToolSpec(
                name="get_alarms",
                title="Get Alarms",
                description=(
                    "List individual alarm records filtered by asset, site, unit, severity, "
                    "status, type and start time, sorted and paginated. Use it to obtain "
                    "alarm_id values for the priority and recommendation tools, or to inspect "
                    "what happened inside a period. Set fetch_all_pages to let the server "
                    "follow pagination up to max_items. For counts and KPIs prefer "
                    "get_alarm_summary."
                ),
                input_model=GetAlarmsInput,
                output_model=GetAlarmsOutput,
                handler=self.get_alarms,
            ),
            ToolSpec(
                name="get_alarm_details",
                title="Get Alarm Details",
                description=(
                    "Read one alarm by alarm_id, including how often it recurred in the last "
                    "30 days and the identifier of its previous occurrence."
                ),
                input_model=AlarmReference,
                output_model=AlarmDetails,
                handler=self.get_alarm_details,
            ),
            ToolSpec(
                name="get_alarm_summary",
                title="Summarize Alarms",
                description=(
                    "Aggregate alarms over a period into groups (by alarm_name, asset, "
                    "severity, type, site, unit or status) and compute KPIs per group: "
                    "alarm_count, recurring_rate, avg_ack_delay, critical_count, "
                    "suppression_candidate_rate, active_count, avg_duration. Use it to find "
                    "which alarms recur most on an asset. Groups are ordered by alarm_count, "
                    "highest first."
                ),
                input_model=AlarmSummaryRequest,
                output_model=AlarmSummary,
                handler=self.get_alarm_summary,
            ),
            ToolSpec(
                name="get_alarm_trends",
                title="Get Alarm Trends",
                description=(
                    "Compute alarm metrics per hour, day or week over a period and report "
                    "whether each metric is increasing, decreasing or stable. Use it to see "
                    "whether a problem is getting worse or how acknowledgement delay develops."
                ),
                input_model=AlarmTrendsRequest,
                output_model=AlarmTrends,
                handler=self.get_alarm_trends,
            ),
            ToolSpec(
                name="analyze_alarm_correlation",
                title="Analyze Alarm Correlation",
                description=(
                    "Find pairs of alarms on the given assets where one tends to follow the "
                    "other within a lag window. Each pair has support, confidence, lift and "
                    "average lag. Use it to identify cause-and-effect chains and likely "
                    "contributing factors, for example low suction pressure followed by high "
                    "vibration."
                ),
                input_model=AlarmCorrelationRequest,
                output_model=AlarmCorrelation,
                handler=self.analyze_alarm_correlation,
            ),
            ToolSpec(
                name="analyze_alarm_flood",
                title="Analyze Alarm Floods",
                description=(
                    "Detect alarm floods in a unit or at a site: periods in which the number "
                    "of alarms inside a rolling window exceeds a threshold. Returns each flood "
                    "window with its start, end, alarm count and the alarms and assets that "
                    "contributed most."
                ),
                input_model=FloodAnalysisRequest,
                output_model=FloodAnalysis,
                handler=self.analyze_alarm_flood,
            ),
            ToolSpec(
                name="get_rationalization_candidates",
                title="Get Rationalization Candidates",
                description=(
                    "List alarms that should be reviewed because they are recurring, stale "
                    "(active for a long time) or chattering (repeating in quick succession). "
                    "Each candidate has occurrence counts, the reasons, a suggested action "
                    "and a score."
                ),
                input_model=RationalizationRequest,
                output_model=RationalizationCandidates,
                handler=self.get_rationalization_candidates,
            ),
            ToolSpec(
                name="score_alarm_priority",
                title="Score Alarm Priority",
                description=(
                    "Compute the priority score (0 to 100) and priority band (P1 highest to "
                    "P4) of one alarm, with the factors behind it and the recommended response "
                    "time. Call it for several alarms to find the one that needs attention "
                    "first."
                ),
                input_model=AlarmReference,
                output_model=PriorityScore,
                handler=self.score_alarm_priority,
            ),
            ToolSpec(
                name="get_operator_recommendations",
                title="Get Operator Recommendations",
                description=(
                    "Read the recommended operator actions and probable causes for one alarm. "
                    "Optionally includes related alarms raised around the same time, the "
                    "asset's context and the historical pattern of this alarm."
                ),
                input_model=OperatorRecommendationsRequest,
                output_model=OperatorRecommendations,
                handler=self.get_operator_recommendations,
            ),
            ToolSpec(
                name="generate_kpi_calculation",
                title="Generate KPI Calculation",
                description=(
                    "Register a KPI calculation (alarm_flood_index, critical_alarm_density, "
                    "operator_response_efficiency or nuisance_alarm_score) for a site, unit or "
                    "set of assets over a period. Returns calculation_id, which must be passed "
                    "to execute_kpi_calculation to obtain the value."
                ),
                input_model=GenerateCalculationRequest,
                output_model=GeneratedCalculation,
                handler=self.generate_kpi_calculation,
                # Registering a calculation stores a record in the source
                # system. It changes no plant data, so it needs no approval,
                # but it is neither read-only nor idempotent, and a client
                # that retries only read-only tools will not repeat it.
                read_only=False,
                idempotent=False,
            ),
            ToolSpec(
                name="execute_kpi_calculation",
                title="Execute KPI Calculation",
                description=(
                    "Run a calculation registered with generate_kpi_calculation and return "
                    "its value, unit, target, whether the target is met, and a breakdown."
                ),
                input_model=ExecuteCalculationRequest,
                output_model=CalculationResult,
                handler=self.execute_kpi_calculation,
            ),
            ToolSpec(
                name="get_kpi_definitions",
                title="Get KPI Definitions",
                description=(
                    "Read the catalogue of alarm management KPIs with their formulas, units "
                    "and targets. Use it to explain what a KPI value means."
                ),
                input_model=NoArguments,
                output_model=KpiDefinitions,
                handler=self.get_kpi_definitions,
            ),
        ]
