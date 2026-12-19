"""Playbooks: the plans the rule-based planner builds for each intent.

A playbook is a function from the entities of a request to a list of plan
steps. It is parameterised by what the request names (asset, period,
severity, site, unit, KPI) and wires steps together with bindings, so the
same playbook serves any asset or scope, not one sample question.

Playbooks only describe steps. Whether each tool is actually available is
decided afterwards by the plan validator, which marks steps it cannot run.
"""

from dataclasses import dataclass
from typing import Any

from copilot.domain.plan import PlanStep
from copilot.planning.bindings import as_literal
from copilot.planning.entities import Entities
from opskit.timeutil import to_iso

ALARM = "alarm-management"
MAINTENANCE = "maintenance-workorders"
ISSUES = "issue-tracker"

ASSET_ID = "{{asset: results[0].asset_id}}"
ASSET_NAME = "{{asset: results[0].asset_name}}"
ASSET_TAG = "{{asset: results[0].tag}}"
ASSET_TYPE = "{{asset: results[0].asset_type}}"

_WEEKLY_BUCKET_FROM_DAYS = 35
_CORRELATION_LAG_MINUTES = 30
_PRIORITY_CANDIDATES = 8
_RETRIEVAL_TOP_K = 6

KPI_TITLES = {
    "operator_response_efficiency": "operator response efficiency",
    "alarm_flood_index": "alarm flood index",
    "critical_alarm_density": "critical alarm density",
    "nuisance_alarm_score": "nuisance alarm score",
}
_KPI_TREND_METRIC = {"operator_response_efficiency": "avg_ack_delay"}


@dataclass(frozen=True, slots=True)
class Scope:
    """Where a playbook looks: one asset, or a site and unit."""

    asset_query: str | None
    site: str | None
    unit: str | None

    def is_empty(self) -> bool:
        """Return True when the request names neither an asset nor a site or unit."""
        return self.asset_query is None and self.site is None and self.unit is None

    def filters(self) -> dict[str, Any]:
        """Return the scope as arguments for a scoped analysis tool."""
        if self.asset_query is not None:
            return {"asset_ids": [ASSET_ID]}
        return _present({"site": self.site, "unit": self.unit})


def tool(step_id: str, server: str, name: str, purpose: str, arguments: dict[str, Any]) -> PlanStep:
    """Build a tool step."""
    return PlanStep(
        id=step_id, kind="tool", purpose=purpose, server=server, tool=name, arguments=arguments
    )


def resolve_asset(query: str) -> PlanStep:
    """Build the step that turns a named asset into its identifiers."""
    return tool(
        "asset",
        ALARM,
        "search_assets",
        f"Resolve '{query}' to an asset",
        {"query": query, "limit": 5},
    )


def time_range(entities: Entities) -> dict[str, str]:
    """Return the request's period as a time_range argument."""
    return {"start_time": to_iso(entities.window.start), "end_time": to_iso(entities.window.end)}


def investigate(entities: Entities, scope: Scope) -> list[PlanStep]:
    """Investigate the alarms of one asset: what recurs, why, and what to do."""
    query = scope.asset_query or ""
    period = time_range(entities)
    severity = _present({"severity": entities.severities})
    bucket = "weekly" if _window_days(entities) > _WEEKLY_BUCKET_FROM_DAYS else "daily"
    return [
        resolve_asset(query),
        tool(
            "metadata",
            ALARM,
            "get_asset_metadata",
            "Read design limits, alarm setpoints and related equipment",
            {"asset_id": ASSET_ID},
        ),
        tool(
            "summary",
            ALARM,
            "get_alarm_summary",
            "Count the alarms by name to find what recurs",
            {
                "asset_ids": [ASSET_ID],
                "time_range": period,
                **severity,
                "group_by": ["alarm_name"],
                "kpis": ["alarm_count", "recurring_rate", "avg_ack_delay"],
            },
        ),
        tool(
            "trend",
            ALARM,
            "get_alarm_trends",
            "See whether the alarm rate is rising or falling",
            {
                "asset_ids": [ASSET_ID],
                "time_range": period,
                **severity,
                "bucket": bucket,
                "metrics": ["alarm_count"],
            },
        ),
        tool(
            "correlation",
            ALARM,
            "analyze_alarm_correlation",
            "Find alarms that follow one another, as pointers to the cause",
            {
                "asset_ids": [ASSET_ID],
                "time_range": period,
                "lag_window_minutes": _CORRELATION_LAG_MINUTES,
                "severity_threshold": "medium",
                "min_support": 2,
            },
        ),
        tool(
            "latest",
            ALARM,
            "get_alarms",
            "Find the most recent matching alarm",
            {
                "asset_id": ASSET_ID,
                **severity,
                "start_time": period["start_time"],
                "end_time": period["end_time"],
                "page_size": 1,
                "sort_by": "start_time",
                "sort_order": "desc",
            },
        ),
        tool(
            "recommendations",
            ALARM,
            "get_operator_recommendations",
            "Read the recommended operator actions and probable causes",
            {
                "alarm_id": "{{latest: alarms[0].alarm_id}}",
                "include_related": True,
                "include_asset_context": True,
                "include_historical_pattern": True,
            },
        ),
        maintenance_history(ASSET_TAG),
        PlanStep(
            id="documents",
            kind="retrieval",
            purpose="Retrieve the operating procedure and troubleshooting guidance",
            query=(
                f"{ASSET_TYPE} {{{{summary: groups[:3].key.alarm_name}}}} "
                "operating procedure troubleshooting"
            ),
            fallback_query=f"{query} operating procedure troubleshooting",
            filters={"asset_classes": [ASSET_TYPE, "general"], "asset_tags": ASSET_TAG},
            top_k=_RETRIEVAL_TOP_K,
        ),
    ]


def issue_draft(entities: Entities) -> PlanStep:
    """Draft a GitHub issue from the results of an investigation."""
    label = f"{' and '.join(entities.severities)} " if entities.severities else ""
    return tool(
        "issue",
        ISSUES,
        "draft_issue",
        "Draft a GitHub issue from the findings",
        {
            "title": f"Recurring {label}alarms on {ASSET_NAME}",
            "summary": (
                f"{ASSET_NAME} ({ASSET_TAG}) raised {{{{summary: totals.alarm_count}}}} {label}"
                f"alarms between {to_iso(entities.window.start)} and "
                f"{to_iso(entities.window.end)}. The most frequent are listed below."
            ),
            "asset_name": ASSET_NAME,
            "asset_tag": ASSET_TAG,
            "severity": "high",
            "observations": (
                "{{summary: groups[:5].join(': ', [key.alarm_name, to_string(kpis.alarm_count)])}}"
            ),
            "recommended_actions": "{{recommendations: recommendations[].action}}",
            "references": "{{documents: chunks[:4].citation}}",
        },
    )


def work_order_draft(alarm_binding: str, tag_binding: str, name_binding: str) -> PlanStep:
    """Draft a corrective work order for the asset under investigation."""
    return tool(
        "work_order",
        MAINTENANCE,
        "draft_work_order",
        "Draft a corrective work order",
        {
            "asset_tag": tag_binding,
            "title": f"Investigate recurring alarms on {name_binding}",
            "description": (
                f"Recurring alarms on {name_binding}. Actions recommended by the alarm system: "
                "{{recommendations: recommendations[].action}}."
            ),
            "work_type": "corrective",
            "priority": "high",
            "source_alarm_id": alarm_binding,
        },
    )


def maintenance_history(tag_binding: str, since: str | None = None) -> PlanStep:
    """Read the maintenance history of the asset with the given tag.

    The history is not limited to the period of the request by default:
    maintenance done, or left undone, before the alarms began is often what
    explains them.
    """
    return tool(
        "maintenance",
        MAINTENANCE,
        "get_maintenance_history",
        "Read maintenance history and overdue preventive tasks",
        _present({"asset_tag": tag_binding, "since": since}),
    )


def kpi(entities: Entities, scope: Scope) -> list[PlanStep]:
    """Calculate a KPI, show its trend, and retrieve the guideline that sets its target."""
    calculation = entities.kpi or "operator_response_efficiency"
    period = time_range(entities)
    filters = {**_present({"site": scope.site, "unit": scope.unit}), **period}
    title = KPI_TITLES[calculation]
    return [
        tool(
            "generate",
            ALARM,
            "generate_kpi_calculation",
            f"Register the {title} calculation",
            {"calculation_type": calculation, "filters": filters},
        ),
        tool(
            "execute",
            ALARM,
            "execute_kpi_calculation",
            f"Run the {title} calculation",
            {"calculation_id": "{{generate: calculation_id}}"},
        ),
        tool(
            "trend",
            ALARM,
            "get_alarm_trends",
            "Show how the underlying metric developed over the period",
            {
                **_present({"site": scope.site, "unit": scope.unit}),
                "time_range": period,
                "bucket": "weekly"
                if _window_days(entities) > _WEEKLY_BUCKET_FROM_DAYS
                else "daily",
                "metrics": [_KPI_TREND_METRIC.get(calculation, "alarm_count")],
            },
        ),
        tool("definitions", ALARM, "get_kpi_definitions", "Read the KPI definitions", {}),
        PlanStep(
            id="documents",
            kind="retrieval",
            purpose="Retrieve the guideline that defines the KPI and its target",
            query=f"{title} target guideline alarm response",
            top_k=_RETRIEVAL_TOP_K,
        ),
    ]


def prioritize(scope: Scope, max_candidates: int) -> list[PlanStep]:
    """Find the highest-priority active alarm and gather what an escalation needs."""
    steps: list[PlanStep] = []
    filters: dict[str, Any] = _present({"site": scope.site, "unit": scope.unit})
    if scope.asset_query is not None:
        steps.append(resolve_asset(scope.asset_query))
        filters = {"asset_id": ASSET_ID}
    candidates = min(_PRIORITY_CANDIDATES, max_candidates)
    steps += [
        tool(
            "active",
            ALARM,
            "get_alarms",
            "List the active alarms in scope",
            {
                **filters,
                "status": ["active"],
                "page_size": candidates,
                "sort_by": "severity",
                "sort_order": "desc",
            },
        ),
        PlanStep(
            id="scores",
            kind="tool",
            purpose="Score the priority of each active alarm",
            server=ALARM,
            tool="score_alarm_priority",
            arguments={"alarm_id": "{{item: alarm_id}}"},
            for_each="{{active: alarms}}",
            max_items=candidates,
        ),
        tool(
            "top",
            ALARM,
            "get_alarm_details",
            "Read the alarm with the highest priority score",
            {
                "alarm_id": (
                    "{{scores: max_by(items[?ok], &output.priority_score).output.alarm_id}}"
                )
            },
        ),
        tool(
            "recommendations",
            ALARM,
            "get_operator_recommendations",
            "Read the recommended operator actions for that alarm",
            {
                "alarm_id": "{{top: alarm_id}}",
                "include_related": True,
                "include_asset_context": True,
                "include_historical_pattern": True,
            },
        ),
        maintenance_history("{{top: tag}}"),
        PlanStep(
            id="documents",
            kind="retrieval",
            purpose="Retrieve the escalation procedure and the response guidance for the alarm",
            query="{{top: severity}} alarm escalation procedure escalation levels",
            fallback_query="alarm escalation procedure escalation levels",
            filters={"asset_tags": "{{top: tag}}"},
            top_k=_RETRIEVAL_TOP_K,
        ),
    ]
    return steps


def flood(entities: Entities, scope: Scope) -> list[PlanStep]:
    """Analyse alarm floods in a unit or at a site."""
    where = _present({"site": scope.site, "unit": scope.unit})
    period = time_range(entities)
    return [
        tool(
            "flood",
            ALARM,
            "analyze_alarm_flood",
            "Detect alarm flood windows",
            {**where, "time_range": period},
        ),
        tool(
            "summary",
            ALARM,
            "get_alarm_summary",
            "Count alarms by asset and severity for context",
            {
                **where,
                "time_range": period,
                "group_by": ["asset_name", "severity"],
                "kpis": ["alarm_count"],
            },
        ),
        PlanStep(
            id="documents",
            kind="retrieval",
            purpose="Retrieve what the alarm philosophy says about floods",
            query="alarm flood definition causes operator response alarm philosophy",
            top_k=_RETRIEVAL_TOP_K,
        ),
    ]


def rationalize(entities: Entities, scope: Scope) -> list[PlanStep]:
    """List rationalization candidates and retrieve the applicable standard."""
    steps = [resolve_asset(scope.asset_query)] if scope.asset_query is not None else []
    period = time_range(entities)
    steps += [
        tool(
            "candidates",
            ALARM,
            "get_rationalization_candidates",
            "List recurring, stale and chattering alarms",
            {**scope.filters(), "time_range": period},
        ),
        tool(
            "summary",
            ALARM,
            "get_alarm_summary",
            "Count alarms by name and asset for context",
            {
                **scope.filters(),
                "time_range": period,
                "group_by": ["alarm_name", "asset_name"],
                "kpis": ["alarm_count", "suppression_candidate_rate"],
            },
        ),
        PlanStep(
            id="documents",
            kind="retrieval",
            purpose="Retrieve the rationalization standard",
            query=(
                "{{candidates: candidates[:3].reasons[]}} alarm rationalization chattering "
                "stale deadband delay standard"
            ),
            fallback_query="alarm rationalization chattering stale deadband delay standard",
            top_k=_RETRIEVAL_TOP_K,
        ),
    ]
    return steps


def knowledge(message: str) -> list[PlanStep]:
    """Answer a question about procedures from the documents alone."""
    return [
        PlanStep(
            id="documents",
            kind="retrieval",
            purpose="Search the procedures and guidelines",
            query=as_literal(message.strip()),
            top_k=_RETRIEVAL_TOP_K,
        )
    ]


def _window_days(entities: Entities) -> float:
    return (entities.window.end - entities.window.start).total_seconds() / 86_400


def _present(values: dict[str, Any]) -> dict[str, Any]:
    """Drop the entries whose value is None."""
    return {key: value for key, value in values.items() if value is not None}
