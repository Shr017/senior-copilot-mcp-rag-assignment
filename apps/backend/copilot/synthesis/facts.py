"""Statements derived from tool results.

Each describer reads the structured output of one tool and states what it
says in plain sentences, every one citing the evidence it came from. The
describers are deterministic: the same evidence always yields the same
statements, which is what the offline synthesizer and the tests rely on.

A tool without a describer contributes no statement. Its evidence is still
shown in the execution view and is still available to the language model.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from copilot.domain.answer import Draft, Statement
from copilot.domain.evidence import ToolEvidence
from opskit.logging import get_logger

logger = get_logger(__name__)

_TOP_GROUPS = 5
_TOP_PAIRS = 3
_TOP_CANDIDATES = 3
_TOP_WORK_ORDERS = 3
_SECONDS_PER_MINUTE = 60.0
_PERCENT = 100.0


@dataclass(slots=True)
class Facts:
    """Statements and drafts gathered from tool evidence, by role in the answer."""

    findings: list[Statement] = field(default_factory=list)
    factors: list[Statement] = field(default_factory=list)
    actions: list[Statement] = field(default_factory=list)
    drafts: list[Draft] = field(default_factory=list)
    headlines: list[Statement] = field(default_factory=list)
    focus_terms: dict[str, str] = field(default_factory=dict)
    asset_terms: dict[str, str] = field(default_factory=dict)

    def add_focus(self, evidence: ToolEvidence, *terms: str) -> None:
        """Remember terms found in ``evidence``.

        Document passages that mention one of these terms are later linked to
        the tool evidence that supplied it, which is how the answer explains
        why a document was relevant.
        """
        for term in terms:
            if term and term not in self.focus_terms:
                self.focus_terms[term] = evidence.id

    def add_asset(self, evidence: ToolEvidence, *terms: str) -> None:
        """Remember the names by which the asset under study is known."""
        for term in terms:
            if term and term not in self.asset_terms:
                self.asset_terms[term] = evidence.id

    def headline(self, statement: Statement) -> Statement:
        """Record a finding that belongs in the summary, and return it."""
        self.findings.append(statement)
        self.headlines.append(statement)
        return statement


type Describer = Callable[[ToolEvidence, Any, Facts], None]


def describe(evidence: list[ToolEvidence]) -> Facts:
    """Return the statements that the given tool evidence supports.

    A step that called its tool once per element of a list is described
    element by element, each statement citing the step. Output that does not
    have the shape a describer expects costs that statement and is logged; it
    never costs the answer, and nothing is stated about it.
    """
    facts = Facts()
    for item in evidence:
        describer = _DESCRIBERS.get(item.tool)
        if describer is None or item.output is None:
            continue
        whole = item.tool in _COMPARES_ELEMENTS
        for output in [item.output] if whole else _fan_out_outputs(item.output):
            try:
                describer(item, output, facts)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError):
                logger.exception(
                    "tool_output_not_described", evidence_id=item.id, mcp_tool=item.tool
                )
    return facts


def _say(evidence: ToolEvidence, text: str) -> Statement:
    return Statement(text=text, citations=[evidence.id])


def _minutes(seconds: Any) -> str:
    return f"{float(seconds) / _SECONDS_PER_MINUTE:.1f} min" if seconds is not None else "n/a"


def _day(timestamp: Any) -> str:
    return str(timestamp)[:10] if timestamp else "unknown date"


def _moment(timestamp: Any) -> str:
    return str(timestamp)[:16].replace("T", " ") + " UTC" if timestamp else "unknown time"


# --- alarm-management -------------------------------------------------------


def _search_assets(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    results = output.get("results") or []
    if not results:
        facts.headline(_say(evidence, f"No asset matched '{output.get('query', '')}'."))
        return
    asset = results[0]
    facts.add_asset(evidence, asset["asset_name"], asset["tag"], asset["asset_type"])
    facts.headline(
        _say(
            evidence,
            f"{asset['asset_name']} ({asset['tag']}, {asset['asset_id']}) is a criticality "
            f"{asset['criticality']} {asset['asset_type']} in {asset['unit']}, {asset['site']}.",
        )
    )


def _asset_metadata(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    related = output.get("related_assets") or []
    if related:
        listed = ", ".join(f"{item['asset_name']} ({item['relationship']})" for item in related)
        facts.findings.append(_say(evidence, f"Related equipment: {listed}."))


def _alarm_summary(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    totals = output.get("totals") or {}
    period = output.get("time_range") or {}
    severities = (evidence.arguments or {}).get("severity")
    label = f"{' and '.join(severities)} " if severities else ""
    sentence = (
        f"{int(totals.get('alarm_count') or 0)} {label}alarms were raised between "
        f"{_day(period.get('start_time'))} and {_day(period.get('end_time'))}."
    )
    groups = (output.get("groups") or [])[:_TOP_GROUPS]
    if groups:
        ranked = ", ".join(
            f"{' / '.join(group['key'].values())} ({int(group['kpis'].get('alarm_count') or 0)})"
            for group in groups
        )
        sentence += f" Most frequent: {ranked}."
        for group in groups:
            facts.add_focus(evidence, *group["key"].values())
    facts.headline(_say(evidence, sentence))
    extras: list[str] = []
    if totals.get("recurring_rate") is not None:
        extras.append(f"{totals['recurring_rate']:.0f} percent of them were recurrences")
    if totals.get("avg_ack_delay") is not None:
        extras.append(f"the average acknowledgement delay was {_minutes(totals['avg_ack_delay'])}")
    if extras:
        facts.findings.append(_say(evidence, f"{'; '.join(extras).capitalize()}."))


def _alarm_trends(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    for metric, assessment in (output.get("trend") or {}).items():
        change = assessment.get("change_percent")
        suffix = f" ({change:+.0f} percent)" if change is not None else ""
        name = metric.replace("_", " ")
        facts.findings.append(
            _say(evidence, f"Over the period, {name} is {assessment['direction']}{suffix}.")
        )


def _correlation(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    for pair in (output.get("pairs") or [])[:_TOP_PAIRS]:
        source, target = pair["source"], pair["target"]
        facts.add_focus(evidence, source["alarm_name"], target["alarm_name"])
        facts.factors.append(
            _say(
                evidence,
                f"{source['alarm_name']} on {source['asset_name']} was followed by "
                f"{target['alarm_name']} on {target['asset_name']} {pair['support']} times, on "
                f"average {_minutes(pair['avg_lag_seconds'])} later "
                f"({pair['confidence'] * _PERCENT:.0f} percent of occurrences).",
            )
        )


def _flood(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    windows = output.get("flood_windows") or []
    scope = output.get("unit") or output.get("site") or "the selected scope"
    if not windows:
        facts.headline(_say(evidence, f"No alarm flood was found in {scope}."))
        return
    worst = max(windows, key=lambda window: window["alarm_count"])
    leaders = ", ".join(
        f"{item['alarm_name']} on {item['asset_name']} ({item['count']})"
        for item in worst.get("top_alarms", [])[:_TOP_PAIRS]
    )
    facts.headline(
        _say(
            evidence,
            f"{len(windows)} alarm flood window(s) were found in {scope}, covering "
            f"{output.get('percent_time_in_flood', 0):.2f} percent of the period. The largest "
            f"had {worst['alarm_count']} alarms starting {_moment(worst['start'])}; leading "
            f"alarms: {leaders}.",
        )
    )


def _rationalization(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    for index, candidate in enumerate((output.get("candidates") or [])[:_TOP_CANDIDATES]):
        facts.add_focus(evidence, candidate["alarm_name"])
        record = facts.headline if index == 0 else facts.findings.append
        record(
            _say(
                evidence,
                f"{candidate['alarm_name']} on {candidate['asset_name']} is a rationalization "
                f"candidate ({', '.join(candidate['reasons'])}; "
                f"{candidate['occurrence_count']} occurrences). "
                f"Suggested: {candidate['suggested_action']}",
            )
        )


def _priority(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    scores = _fan_out_outputs(output)
    if not scores:
        return
    top = max(scores, key=lambda score: score["priority_score"])
    facts.add_focus(evidence, top["alarm_name"])
    compared = f" of {len(scores)} scored" if len(scores) > 1 else ""
    facts.headline(
        _say(
            evidence,
            f"Highest priority{compared}: {top['alarm_name']} on {top['asset_name']} "
            f"({top['alarm_id']}) scores {top['priority_score']:.0f} of 100, band "
            f"{top['priority_band']}, with a recommended response within "
            f"{top['recommended_response_time_minutes']} minutes.",
        )
    )
    drivers = sorted(top.get("factors") or [], key=lambda f: f["contribution"], reverse=True)[:2]
    if drivers:
        facts.factors.append(
            _say(
                evidence,
                "The score is driven mainly by "
                + " and ".join(f"{driver['name']} ({driver['detail']})" for driver in drivers)
                + ".",
            )
        )


def _alarms(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    alarms = output.get("alarms") or []
    if not alarms:
        facts.findings.append(_say(evidence, "No alarm matched the filters."))
        return
    latest = alarms[0]
    facts.add_focus(evidence, latest["alarm_name"])
    facts.findings.append(
        _say(
            evidence,
            f"{output.get('total_items', len(alarms))} alarm(s) match; the first is "
            f"{latest['alarm_name']} on {latest['asset_name']} ({latest['alarm_id']}, "
            f"{latest['severity']}, {latest['status']}) raised {_moment(latest['start_time'])}.",
        )
    )


def _alarm_details(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    facts.add_focus(evidence, output["alarm_name"])
    facts.findings.append(
        _say(
            evidence,
            f"{output['alarm_name']} on {output['asset_name']} ({output['alarm_id']}) is "
            f"{output['status']} and recurred {output['recurrence_count_30d']} times in the "
            "last 30 days.",
        )
    )


def _recommendations(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    facts.add_focus(evidence, output.get("alarm_name", ""))
    for cause in output.get("probable_causes") or []:
        facts.factors.append(
            _say(evidence, f"Probable cause ({cause['likelihood']} likelihood): {cause['cause']}.")
        )
    for step in output.get("recommendations") or []:
        facts.actions.append(_say(evidence, f"{step['action']} ({step['rationale']})"))
    pattern = output.get("historical_pattern")
    if pattern:
        facts.findings.append(
            _say(
                evidence,
                f"{output['alarm_name']} occurred {pattern['occurrences_last_90_days']} times "
                "in the last 90 days"
                + (
                    f", most often together with {pattern['most_common_co_alarm']}."
                    if pattern.get("most_common_co_alarm")
                    else "."
                ),
            )
        )


def _calculation(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    result = output.get("result") or {}
    name = str(output.get("calculation_type", "KPI")).replace("_", " ")
    facts.add_focus(evidence, name)
    value = result.get("value")
    sentence = f"{name.capitalize()} is {value} {result.get('unit', '')}".rstrip()
    if result.get("target") is not None:
        verdict = "meets" if result.get("meets_target") else "does not meet"
        sentence += f", which {verdict} the target of {result['target']}"
    facts.headline(_say(evidence, f"{sentence}. {result.get('interpretation', '')}".strip()))
    breakdown = result.get("breakdown") or []
    if breakdown:
        parts = ", ".join(f"{item['key']}: {item['value']}" for item in breakdown[:_TOP_GROUPS])
        facts.findings.append(_say(evidence, f"Breakdown: {parts}."))


# --- maintenance-workorders -------------------------------------------------


def _maintenance_history(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    summary = output.get("summary") or {}
    asset = output.get("asset") or {}
    facts.findings.append(
        _say(
            evidence,
            f"Maintenance history of {asset.get('asset_name', 'the asset')}: "
            f"{summary.get('total_work_orders', 0)} work orders, "
            f"{summary.get('open_work_orders', 0)} still open, "
            f"{summary.get('corrective_work_orders', 0)} corrective.",
        )
    )
    for task in output.get("preventive_tasks") or []:
        if task["state"] == "overdue":
            facts.add_focus(evidence, task["task_name"])
            facts.factors.append(
                _say(
                    evidence,
                    f"Preventive task '{task['task_name']}' is {task['days_overdue']} days "
                    f"overdue (interval {task['interval_days']} days, last done "
                    f"{_day(task['last_completed_at'])}).",
                )
            )
    with_findings = [order for order in output.get("work_orders") or [] if order.get("findings")]
    for order in with_findings[:_TOP_WORK_ORDERS]:
        facts.factors.append(
            _say(
                evidence,
                f"{order['work_order_id']} ({order['title']}, {order['status']}, "
                f"{_day(order['completed_at'] or order['created_at'])}): {order['findings']}",
            )
        )


def _work_order_draft(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    draft = output.get("draft") or {}
    facts.drafts.append(
        Draft(
            kind="work_order",
            title=draft.get("title", "Work order"),
            body=(
                f"Asset: {draft.get('asset_name')} ({draft.get('asset_tag')})\n"
                f"Type: {draft.get('work_type')}   Priority: {draft.get('priority')}\n\n"
                f"{draft.get('description', '')}"
            ),
            step_id=evidence.step_id,
        )
    )
    for warning in output.get("warnings") or []:
        facts.findings.append(_say(evidence, warning))


# --- issue-tracker ----------------------------------------------------------


def _issue_draft(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    facts.drafts.append(
        Draft(
            kind="github_issue",
            title=output.get("title", "Issue"),
            body=output.get("body", ""),
            labels=list(output.get("labels") or []),
            step_id=evidence.step_id,
        )
    )
    for warning in output.get("warnings") or []:
        facts.findings.append(_say(evidence, warning))


def _issue_search(evidence: ToolEvidence, output: Any, facts: Facts) -> None:
    issues = output.get("issues") or []
    if not issues:
        facts.findings.append(_say(evidence, "No existing issue matches."))
        return
    listed = ", ".join(f"#{issue['number']} {issue['title']}" for issue in issues[:_TOP_GROUPS])
    facts.findings.append(_say(evidence, f"Existing issues: {listed}."))


def _fan_out_outputs(output: Any) -> list[dict[str, Any]]:
    """Return the per-element outputs of a for_each step, or the single output."""
    if isinstance(output, dict) and isinstance(output.get("items"), list):
        return [item["output"] for item in output["items"] if item.get("ok")]
    return [output] if isinstance(output, dict) else []


# Describers that read every element of a for_each step at once, because
# what they state is a comparison between the elements.
_COMPARES_ELEMENTS = frozenset({"score_alarm_priority"})

_DESCRIBERS: dict[str, Describer] = {
    "search_assets": _search_assets,
    "get_asset_metadata": _asset_metadata,
    "get_alarm_summary": _alarm_summary,
    "get_alarm_trends": _alarm_trends,
    "analyze_alarm_correlation": _correlation,
    "analyze_alarm_flood": _flood,
    "get_rationalization_candidates": _rationalization,
    "score_alarm_priority": _priority,
    "get_alarms": _alarms,
    "get_alarm_details": _alarm_details,
    "get_operator_recommendations": _recommendations,
    "execute_kpi_calculation": _calculation,
    "get_maintenance_history": _maintenance_history,
    "draft_work_order": _work_order_draft,
    "draft_issue": _issue_draft,
    "search_issues": _issue_search,
}
