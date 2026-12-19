"""Tests for entity extraction, intent rules and the rule-based planner.

The planner is checked against the schemas of the real MCP servers, so every
playbook is proven to produce arguments those servers accept.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import anyio
import pytest

from copilot.domain.plan import Plan
from copilot.domain.record import AssetMemory, ConversationContext, RunRecord, TurnMemory
from copilot.domain.run import StepRun
from copilot.planning.base import Clarification, PlanningContext, Recall
from copilot.planning.entities import extract_asset_query, extract_entities, extract_window
from copilot.planning.intents import Intent, classify
from copilot.planning.rule_planner import RuleBasedPlanner
from copilot.planning.validator import PlanValidator
from copilot.registry.registry import ToolRegistry
from support.mcp import config_for, in_process_factory
from support.stack import ALARM_SERVER, ISSUES_SERVER, MAINTENANCE_SERVER, build_servers

NOW = datetime(2026, 7, 1, tzinfo=UTC)
ACCEPTANCE = (
    "Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the last 90 days, "
    "identify likely contributing factors, retrieve the relevant operating procedure, and "
    "provide recommended actions with source evidence."
)


# --- entities ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (ACCEPTANCE, "Boiler Feed Pump 101"),
        (
            "Find recurring alarms for boiler feed pump 102 and prepare an issue",
            "boiler feed pump 102",
        ),
        ("What is wrong with PGC-301?", "PGC-301"),
        ("Show alarms on Process Gas Compressor 301 in Unit 3", "Process Gas Compressor 301"),
        ("Investigate Boiler 2 trips", "Boiler 2"),
        ("Analyse alarm floods in Unit 2 over the last 30 days", None),
        ("Calculate operator response efficiency for the last 60 days", None),
        ("Which alarms are chattering?", None),
    ],
)
def test_asset_named_in_a_request_is_found(message: str, expected: str | None) -> None:
    assert extract_asset_query(message) == expected


@pytest.mark.parametrize(
    ("message", "days"),
    [
        ("over the last 90 days", 90),
        ("in the past 2 weeks", 14),
        ("previous 3 months", 90),
        ("last 48 hours", 2),
        ("alarms last week", 7),
        ("over the past quarter", 90),
    ],
)
def test_relative_periods_are_resolved_against_the_reference_time(message: str, days: int) -> None:
    window = extract_window(message, NOW)

    assert window.end == NOW
    assert window.start == NOW - timedelta(days=days)
    assert window.explicit is True


def test_absolute_periods_are_read() -> None:
    between = extract_window("alarms between 2026-05-01 and 2026-06-01T12:00:00Z", NOW)
    since = extract_window("alarms since 2026-06-15", NOW)

    assert (between.start, between.end) == (
        datetime(2026, 5, 1, tzinfo=UTC),
        datetime(2026, 6, 1, 12, tzinfo=UTC),
    )
    assert (since.start, since.end) == (datetime(2026, 6, 15, tzinfo=UTC), NOW)


def test_missing_or_reversed_period_falls_back_to_the_default() -> None:
    default = extract_window("investigate the pump", NOW)
    reversed_dates = extract_window("between 2026-06-01 and 2026-05-01", NOW)

    assert default.start == NOW - timedelta(days=30)
    assert default.explicit is False
    assert reversed_dates.explicit is False


def test_severity_site_unit_and_kpi_are_read() -> None:
    entities = extract_entities(
        "Calculate operator response efficiency for critical alarms at south plant unit 4", NOW
    )

    assert entities.severities == ["critical"]
    assert entities.site == "SouthPlant"
    assert entities.unit == "Unit 4"
    assert entities.kpi == "operator_response_efficiency"
    assert extract_entities(ACCEPTANCE, NOW).severities == ["high", "critical"]
    assert extract_entities("alarms at EastRefinery", NOW).site == "EastRefinery"
    assert extract_entities("what is the nuisance alarm score", NOW).kpi == "nuisance_alarm_score"
    assert extract_entities("hello", NOW).severities is None


# --- intents ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        (ACCEPTANCE, Intent.INVESTIGATE),
        (
            "Find recurring alarms for a named asset and prepare a GitHub issue draft",
            Intent.INVESTIGATE,
        ),
        ("Calculate operator response efficiency and retrieve the guideline", Intent.KPI),
        (
            "Identify the highest-priority alarm and prepare an escalation summary",
            Intent.PRIORITIZE,
        ),
        ("Show which MCP server and tool handled each step", Intent.EXPLAIN_TRACE),
        (
            "Explain how the document evidence influenced the recommendation",
            Intent.EXPLAIN_EVIDENCE,
        ),
        ("Analyse alarm floods in Unit 2", Intent.FLOOD),
        ("Which alarms are chattering in Unit 4?", Intent.RATIONALIZE),
        ("What does the alarm philosophy say about standing alarms?", Intent.KNOWLEDGE),
        ("What does the escalation procedure require for a P1 alarm?", Intent.KNOWLEDGE),
        ("Yes, create the issue", Intent.CONFIRM_WRITE),
        ("go ahead and create it", Intent.CONFIRM_WRITE),
        ("Good morning", Intent.UNKNOWN),
    ],
)
def test_requests_are_classified(message: str, intent: Intent) -> None:
    assert classify(message).intent is intent


def test_requested_drafts_are_detected() -> None:
    both = classify("Investigate BFP-101, draft a GitHub issue and a work order")

    assert both.wants_issue
    assert both.wants_work_order
    assert not classify(ACCEPTANCE).wants_issue


# --- planner ----------------------------------------------------------------


def make_registry(tmp_path: Path, *, without: str | None = None) -> ToolRegistry:
    servers = build_servers(tmp_path / "issues.json")
    if without is not None:
        del servers[without]
    return ToolRegistry(
        [config_for(ALARM_SERVER), config_for(MAINTENANCE_SERVER), config_for(ISSUES_SERVER)],
        client_factory=in_process_factory(servers),
    )


@pytest.fixture
def planner(tmp_path: Path) -> RuleBasedPlanner:
    registry = make_registry(tmp_path)
    anyio.run(registry.refresh)
    return RuleBasedPlanner(PlanValidator(registry, max_steps=16, max_fan_out=8), max_fan_out=8)


def context(message: str, conversation: ConversationContext | None = None) -> PlanningContext:
    return PlanningContext(
        message=message,
        now=NOW,
        now_source="the alarm system clock",
        conversation=conversation or ConversationContext(conversation_id="conv-1"),
    )


def steps_of(plan: Plan) -> dict[str, Any]:
    return {step.id: step for step in plan.steps}


@pytest.mark.anyio
async def test_acceptance_request_becomes_a_cross_server_plan_with_retrieval(
    planner: RuleBasedPlanner,
) -> None:
    plan = await planner.plan(context(ACCEPTANCE))

    assert isinstance(plan, Plan)
    assert plan.intent == "investigate_alarms"
    assert plan.planner == "rule-based"
    steps = steps_of(plan)
    assert list(steps) == [
        "asset",
        "metadata",
        "summary",
        "trend",
        "correlation",
        "latest",
        "maintenance",
        "recommendations",
        "documents",
    ]
    assert steps["asset"].arguments == {"query": "Boiler Feed Pump 101", "limit": 5}
    summary = steps["summary"].arguments
    assert summary["asset_ids"] == ["{{asset: results[0].asset_id}}"]
    assert summary["severity"] == ["high", "critical"]
    assert summary["time_range"] == {
        "start_time": "2026-04-02T00:00:00Z",
        "end_time": "2026-07-01T00:00:00Z",
    }
    assert steps["trend"].arguments["bucket"] == "weekly"
    assert steps["recommendations"].depends_on == ["latest"]
    assert steps["maintenance"].server == MAINTENANCE_SERVER
    assert steps["maintenance"].arguments["asset_tag"] == "{{asset: results[0].tag}}"
    documents = steps["documents"]
    assert documents.kind == "retrieval"
    assert documents.depends_on == ["asset", "summary"]
    assert "{{summary: groups[:3].key.alarm_name}}" in documents.query
    assert documents.fallback_query == "Boiler Feed Pump 101 operating procedure troubleshooting"
    assert plan.time_range is not None
    assert plan.time_range.start_time == NOW - timedelta(days=90)
    assert all(step.unavailable_reason is None for step in plan.steps)
    assert plan.assumptions == [
        "Periods are relative to 2026-07-01T00:00:00Z, taken from the alarm system clock."
    ]


@pytest.mark.anyio
async def test_issue_and_work_order_drafts_are_added_when_asked_for(
    planner: RuleBasedPlanner,
) -> None:
    plan = await planner.plan(
        context("Find recurring alarms for BFP-101, prepare a GitHub issue draft and a work order")
    )

    assert isinstance(plan, Plan)
    steps = steps_of(plan)
    assert steps["issue"].server == ISSUES_SERVER
    assert steps["issue"].tool == "draft_issue"
    assert steps["issue"].depends_on == ["asset", "documents", "recommendations", "summary"]
    assert steps["work_order"].tool == "draft_work_order"
    assert "No period was given, so the last 30 days are used." in plan.assumptions
    assert not any(step.tool in ("create_issue", "create_work_order") for step in plan.steps)


@pytest.mark.anyio
async def test_kpi_request_chains_generate_into_execute(planner: RuleBasedPlanner) -> None:
    plan = await planner.plan(
        context("Calculate operator response efficiency for SouthPlant over the last 60 days")
    )

    assert isinstance(plan, Plan)
    assert plan.intent == "kpi_calculation"
    steps = steps_of(plan)
    assert steps["generate"].arguments == {
        "calculation_type": "operator_response_efficiency",
        "filters": {
            "site": "SouthPlant",
            "start_time": "2026-05-02T00:00:00Z",
            "end_time": "2026-07-01T00:00:00Z",
        },
    }
    assert steps["execute"].arguments == {"calculation_id": "{{generate: calculation_id}}"}
    assert steps["trend"].arguments["metrics"] == ["avg_ack_delay"]
    assert (
        steps["documents"].query == "operator response efficiency target guideline alarm response"
    )


@pytest.mark.anyio
async def test_prioritize_request_fans_out_scoring_and_selects_the_maximum(
    planner: RuleBasedPlanner,
) -> None:
    plan = await planner.plan(
        context(
            "Identify the highest-priority alarm at EastRefinery, fetch related maintenance "
            "history, and prepare an escalation summary"
        )
    )

    assert isinstance(plan, Plan)
    assert plan.intent == "prioritize_and_escalate"
    steps = steps_of(plan)
    assert steps["active"].arguments["site"] == "EastRefinery"
    assert steps["active"].arguments["status"] == ["active"]
    assert steps["scores"].for_each == "{{active: alarms}}"
    assert steps["scores"].max_items == 8
    assert "max_by(items[?ok], &output.priority_score)" in steps["top"].arguments["alarm_id"]
    assert steps["maintenance"].arguments == {"asset_tag": "{{top: tag}}"}
    assert (
        steps["documents"].query == "{{top: severity}} alarm escalation procedure escalation levels"
    )
    assert steps["documents"].fallback_query == "alarm escalation procedure escalation levels"


@pytest.mark.anyio
async def test_flood_request_needs_a_unit_or_site(planner: RuleBasedPlanner) -> None:
    scoped = await planner.plan(context("Analyse alarm floods in Unit 2 over the last 30 days"))
    unscoped = await planner.plan(context("Were there any alarm floods?"))

    assert isinstance(scoped, Plan)
    assert steps_of(scoped)["flood"].arguments["unit"] == "Unit 2"
    assert isinstance(unscoped, Clarification)
    assert "unit or site" in unscoped.question


@pytest.mark.anyio
async def test_rationalization_request_can_cover_a_unit_or_an_asset(
    planner: RuleBasedPlanner,
) -> None:
    by_unit = await planner.plan(context("Which alarms are chattering in Unit 4?"))
    by_asset = await planner.plan(context("Is RD-402 a nuisance alarm source?"))

    assert isinstance(by_unit, Plan)
    assert isinstance(by_asset, Plan)
    assert steps_of(by_unit)["candidates"].arguments["unit"] == "Unit 4"
    assert "asset" not in steps_of(by_unit)
    assert steps_of(by_asset)["candidates"].arguments["asset_ids"] == [
        "{{asset: results[0].asset_id}}"
    ]


@pytest.mark.anyio
async def test_knowledge_question_is_a_single_retrieval_step(planner: RuleBasedPlanner) -> None:
    plan = await planner.plan(context("What does the alarm philosophy say about standing alarms?"))

    assert isinstance(plan, Plan)
    assert [step.kind for step in plan.steps] == ["retrieval"]
    assert plan.steps[0].query == "What does the alarm philosophy say about standing alarms?"
    assert plan.assumptions[0].startswith("Periods are relative to")


@pytest.mark.anyio
async def test_investigation_without_an_asset_asks_which_one(planner: RuleBasedPlanner) -> None:
    outcome = await planner.plan(context("Investigate the recurring alarms"))

    assert isinstance(outcome, Clarification)
    assert "Which asset" in outcome.question
    assert outcome.suggestions


@pytest.mark.anyio
async def test_request_that_is_not_understood_lists_what_is_possible(
    planner: RuleBasedPlanner,
) -> None:
    outcome = await planner.plan(context("Good morning"))

    assert isinstance(outcome, Clarification)
    assert "investigate alarms" in outcome.question


@pytest.mark.anyio
async def test_unmatched_question_is_searched_for_in_the_documents(
    planner: RuleBasedPlanner,
) -> None:
    plan = await planner.plan(context("May the feed pump keep running with low suction?"))

    assert isinstance(plan, Plan)
    assert plan.intent == "knowledge_lookup"
    assert [step.kind for step in plan.steps] == ["retrieval"]


@pytest.mark.anyio
async def test_a_long_request_is_planned_with_a_shortened_goal(planner: RuleBasedPlanner) -> None:
    request = ACCEPTANCE + " Also consider the following background." + " More detail." * 200

    plan = await planner.plan(context(request))

    assert isinstance(plan, Plan)
    assert plan.intent == "investigate_alarms"
    assert len(plan.goal) == 500
    assert plan.goal.endswith("...")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "period",
    [
        "between 2026-02-30 and 2026-03-15",
        "since 2026-13-01",
        "over the last 3000 years",
        "over the last 99999999999 days",
    ],
)
async def test_a_period_that_cannot_be_resolved_does_not_stop_planning(
    planner: RuleBasedPlanner, period: str
) -> None:
    plan = await planner.plan(context(f"Investigate alarms for Boiler Feed Pump 101 {period}"))

    assert isinstance(plan, Plan)
    assert plan.time_range is not None
    assert plan.time_range.start_time < plan.time_range.end_time


@pytest.mark.anyio
async def test_binding_syntax_typed_by_the_user_is_searched_for_as_text(
    planner: RuleBasedPlanner,
) -> None:
    plan = await planner.plan(
        context("What does the procedure say about {{asset: results[0].tag}} and {{{{x}}}}?")
    )

    assert isinstance(plan, Plan)
    [step] = plan.steps
    assert step.kind == "retrieval"
    assert step.query == "What does the procedure say about {asset: results[0].tag} and {x}?"


@pytest.mark.anyio
async def test_a_plan_the_validator_rejects_becomes_a_clarification(tmp_path: Path) -> None:
    registry = make_registry(tmp_path)
    await registry.refresh()
    too_strict = PlanValidator(registry, max_steps=2, max_fan_out=8)

    outcome = await RuleBasedPlanner(too_strict, max_fan_out=8).plan(context(ACCEPTANCE))

    assert isinstance(outcome, Clarification)
    assert "could not turn that request into a valid plan" in outcome.question


@pytest.mark.anyio
async def test_bare_asset_name_is_treated_as_an_investigation(planner: RuleBasedPlanner) -> None:
    plan = await planner.plan(context("Crude Charge Pump 510"))

    assert isinstance(plan, Plan)
    assert plan.intent == "investigate_alarms"


def remembered(steps: list[StepRun] | None = None) -> ConversationContext:
    memory = TurnMemory(
        intent="investigate_alarms",
        asset=AssetMemory(
            asset_id="AST-1001",
            asset_name="Boiler Feed Pump 101",
            tag="BFP-101",
            asset_type="pump",
            site="NorthPlant",
            unit="Unit 1",
        ),
    )
    last_run = RunRecord(
        run_id="run-1",
        conversation_id="conv-1",
        request_id="req-1",
        trace_id="trace-1",
        message=ACCEPTANCE,
        mode="offline",
        status="completed",
        created_at=NOW,
        duration_ms=1.0,
        steps=steps or [],
        memory=memory,
    )
    return ConversationContext(
        conversation_id="conv-1",
        turn_count=1,
        memory=memory,
        last_run=last_run,
        recent_runs=[last_run],
    )


@pytest.mark.anyio
async def test_follow_up_without_an_asset_continues_with_the_remembered_one(
    planner: RuleBasedPlanner,
) -> None:
    plan = await planner.plan(context("Now investigate the last 7 days", remembered()))

    assert isinstance(plan, Plan)
    assert steps_of(plan)["asset"].arguments["query"] == "BFP-101"
    assert plan.assumptions[0] == (
        "No asset was named, so the asset of the previous turn is used: "
        "Boiler Feed Pump 101 (BFP-101)."
    )


@pytest.mark.anyio
async def test_questions_about_the_previous_answer_are_recalls(planner: RuleBasedPlanner) -> None:
    trace = await planner.plan(
        context("Show which MCP server and tool handled each step", remembered())
    )
    evidence = await planner.plan(
        context("Explain how the document evidence influenced the recommendation", remembered())
    )
    nothing_yet = await planner.plan(context("Show which MCP server handled each step"))

    assert trace == Recall("trace")
    assert evidence == Recall("evidence")
    assert isinstance(nothing_yet, Clarification)


def draft_step(tool: str, output: dict[str, Any]) -> StepRun:
    return StepRun(
        step_id="draft", kind="tool", purpose="Draft", tool=tool, status="completed", output=output
    )


@pytest.mark.anyio
async def test_create_it_files_the_drafted_issue_unchanged(planner: RuleBasedPlanner) -> None:
    drafted = draft_step(
        "draft_issue",
        {
            "title": "Recurring high alarms on Boiler Feed Pump 101",
            "body": "## Summary\nLow Suction Pressure recurs.",
            "labels": ["alarm-management"],
            "possible_duplicates": [],
        },
    )

    plan = await planner.plan(context("Yes, create the issue", remembered([drafted])))

    assert isinstance(plan, Plan)
    assert plan.intent == "confirm_write"
    step = plan.steps[0]
    assert (step.server, step.tool) == (ISSUES_SERVER, "create_issue")
    assert step.arguments == {
        "title": "Recurring high alarms on Boiler Feed Pump 101",
        "body": "## Summary\nLow Suction Pressure recurs.",
        "labels": ["alarm-management"],
    }


@pytest.mark.anyio
async def test_create_it_files_the_drafted_work_order(planner: RuleBasedPlanner) -> None:
    drafted = draft_step(
        "draft_work_order",
        {
            "draft": {
                "asset_tag": "BFP-101",
                "asset_name": "Boiler Feed Pump 101",
                "title": "Clean suction strainer",
                "description": "Differential pressure above the limit.",
                "work_type": "corrective",
                "priority": "high",
                "requested_by": "operations-copilot",
                "source_alarm_id": None,
            }
        },
    )

    plan = await planner.plan(context("go ahead and create the work order", remembered([drafted])))

    assert isinstance(plan, Plan)
    step = plan.steps[0]
    assert (step.server, step.tool) == (MAINTENANCE_SERVER, "create_work_order")
    assert step.arguments == {
        "asset_tag": "BFP-101",
        "title": "Clean suction strainer",
        "description": "Differential pressure above the limit.",
        "work_type": "corrective",
        "priority": "high",
        "requested_by": "operations-copilot",
    }


@pytest.mark.anyio
async def test_create_it_without_a_draft_asks_for_one(planner: RuleBasedPlanner) -> None:
    outcome = await planner.plan(context("create the issue", remembered()))

    assert isinstance(outcome, Clarification)
    assert "no drafted issue or work order" in outcome.question


@pytest.mark.anyio
async def test_step_on_an_unavailable_server_is_kept_and_marked(tmp_path: Path) -> None:
    registry = make_registry(tmp_path, without=MAINTENANCE_SERVER)
    await registry.refresh()
    planner = RuleBasedPlanner(PlanValidator(registry, max_steps=16, max_fan_out=8), max_fan_out=8)

    plan = await planner.plan(context(ACCEPTANCE))

    assert isinstance(plan, Plan)
    marked = {step.id: step.unavailable_reason for step in plan.steps if step.unavailable_reason}
    assert list(marked) == ["maintenance"]
    assert "unavailable" in marked["maintenance"]
