"""Tests for plan validation against the real tool schemas."""

from pathlib import Path
from typing import Any

import anyio
import pytest

from copilot.domain.plan import Plan, PlanStep
from copilot.planning.validator import PlanValidationError, PlanValidator
from copilot.registry.registry import ToolRegistry
from support.mcp import config_for, in_process_factory
from support.stack import ALARM_SERVER, ISSUES_SERVER, MAINTENANCE_SERVER, build_servers

TIME_RANGE = {"start_time": "2026-04-02T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}


@pytest.fixture
def registry(tmp_path: Path) -> ToolRegistry:
    servers = build_servers(tmp_path / "issues.json")
    del servers[MAINTENANCE_SERVER]
    tool_registry = ToolRegistry(
        [config_for(ALARM_SERVER), config_for(MAINTENANCE_SERVER), config_for(ISSUES_SERVER)],
        client_factory=in_process_factory(servers),
    )
    anyio.run(tool_registry.refresh)
    return tool_registry


@pytest.fixture
def validator(registry: ToolRegistry) -> PlanValidator:
    return PlanValidator(registry, max_steps=6, max_fan_out=5)


def tool_step(step_id: str, tool: str, arguments: dict[str, Any], **extra: Any) -> PlanStep:
    return PlanStep(
        id=step_id,
        kind="tool",
        purpose=f"Run {tool}",
        server=extra.pop("server", ALARM_SERVER),
        tool=tool,
        arguments=arguments,
        **extra,
    )


def plan_of(*steps: PlanStep) -> Plan:
    return Plan(intent="test", goal="Test plan", steps=list(steps))


def issues_of(validator: PlanValidator, plan: Plan, *, tolerate: bool = False) -> list[str]:
    with pytest.raises(PlanValidationError) as raised:
        validator.prepare(plan, tolerate_unavailable_tools=tolerate)
    return [str(issue) for issue in raised.value.issues]


SEARCH = tool_step("s1", "search_assets", {"query": "Boiler Feed Pump 101"})
SUMMARY = tool_step(
    "s2",
    "get_alarm_summary",
    {
        "asset_ids": ["{{s1: results[0].asset_id}}"],
        "time_range": TIME_RANGE,
        "severity": ["high", "critical"],
        "group_by": ["alarm_name"],
    },
)
RETRIEVAL = PlanStep(
    id="s3",
    kind="retrieval",
    purpose="Find the operating procedure",
    query="{{s1: results[0].asset_type}} {{s2: groups[:3].key.alarm_name}} procedure",
    fallback_query="boiler feed pump operating procedure",
    filters={"asset_classes": ["{{s1: results[0].asset_type}}", "general"]},
)


def test_valid_plan_gains_dependencies_from_its_bindings(validator: PlanValidator) -> None:
    prepared = validator.prepare(
        plan_of(SEARCH, SUMMARY, RETRIEVAL), tolerate_unavailable_tools=False
    )

    dependencies = {step.id: step.depends_on for step in prepared.steps}
    assert dependencies == {"s1": [], "s2": ["s1"], "s3": ["s1", "s2"]}


def test_steps_are_ordered_so_each_follows_its_dependencies(validator: PlanValidator) -> None:
    prepared = validator.prepare(
        plan_of(RETRIEVAL, SUMMARY, SEARCH), tolerate_unavailable_tools=False
    )

    assert [step.id for step in prepared.steps] == ["s1", "s2", "s3"]


def test_explicit_dependencies_are_kept(validator: PlanValidator) -> None:
    status = tool_step("s0", "get_system_status", {})
    search = SEARCH.model_copy(update={"depends_on": ["s0"]})

    prepared = validator.prepare(plan_of(search, status), tolerate_unavailable_tools=False)

    assert [step.id for step in prepared.steps] == ["s0", "s1"]


def test_empty_plan_is_rejected(validator: PlanValidator) -> None:
    assert issues_of(validator, plan_of()) == ["the plan has no steps"]


def test_plan_over_the_step_limit_is_rejected(validator: PlanValidator) -> None:
    steps = [tool_step(f"s{index}", "get_system_status", {}) for index in range(7)]

    assert "the plan has 7 steps; the limit is 6" in issues_of(validator, plan_of(*steps))


def test_duplicate_and_reserved_identifiers_are_rejected(validator: PlanValidator) -> None:
    item = tool_step("item", "get_system_status", {})

    found = issues_of(validator, plan_of(SEARCH, SEARCH, item))

    assert "step s1: step identifier is used more than once" in found
    assert "step item: 'item' is reserved and cannot be a step id" in found


def test_unknown_tool_is_rejected_with_the_available_tools_listed(validator: PlanValidator) -> None:
    step = tool_step("s1", "delete_all_alarms", {})

    found = issues_of(validator, plan_of(step))

    assert len(found) == 1
    assert "has no tool named 'delete_all_alarms'" in found[0]
    assert "alarm-management.search_assets" in found[0]


def test_tool_on_an_unavailable_server_is_rejected_for_model_plans(
    validator: PlanValidator,
) -> None:
    step = tool_step(
        "s1", "get_maintenance_history", {"asset_tag": "BFP-101"}, server=MAINTENANCE_SERVER
    )

    found = issues_of(validator, plan_of(step))

    assert "MCP server 'maintenance-workorders' is unavailable" in found[0]


def test_tool_on_an_unavailable_server_is_kept_and_marked_when_tolerated(
    validator: PlanValidator,
) -> None:
    step = tool_step(
        "s2", "get_maintenance_history", {"asset_tag": "BFP-101"}, server=MAINTENANCE_SERVER
    )

    prepared = validator.prepare(plan_of(SEARCH, step), tolerate_unavailable_tools=True)

    assert prepared.steps[0].unavailable_reason is None
    assert prepared.steps[1].unavailable_reason is not None
    assert "unavailable" in prepared.steps[1].unavailable_reason


def test_literal_arguments_are_checked_against_the_input_schema(validator: PlanValidator) -> None:
    step = tool_step("s1", "search_assets", {"query": "", "limit": 500, "colour": "blue"})

    found = " | ".join(issues_of(validator, plan_of(step)))

    assert "alarm-management.search_assets query" in found
    assert "limit: 500 is greater than the maximum of 100" in found
    assert "'colour' was unexpected" in found


def test_missing_required_argument_is_reported_even_beside_bindings(
    validator: PlanValidator,
) -> None:
    step = tool_step("s2", "get_alarm_summary", {"asset_ids": ["{{s1: results[0].asset_id}}"]})

    found = " | ".join(issues_of(validator, plan_of(SEARCH, step)))

    assert "'time_range' is a required property" in found


def test_bound_values_are_not_judged_before_they_are_known(validator: PlanValidator) -> None:
    step = tool_step(
        "s2",
        "analyze_alarm_correlation",
        {"asset_ids": "{{s1: results[*].asset_id}}", "time_range": TIME_RANGE},
    )

    prepared = validator.prepare(plan_of(SEARCH, step), tolerate_unavailable_tools=False)

    assert prepared.steps[1].depends_on == ["s1"]


def test_literal_enum_value_beside_a_binding_is_still_checked(validator: PlanValidator) -> None:
    step = tool_step(
        "s2",
        "get_alarm_summary",
        {
            "asset_ids": ["{{s1: results[0].asset_id}}"],
            "time_range": TIME_RANGE,
            "severity": ["catastrophic"],
        },
    )

    found = " | ".join(issues_of(validator, plan_of(SEARCH, step)))

    assert "'catastrophic' is not one of" in found


def test_write_step_does_not_need_its_approval_in_the_plan(validator: PlanValidator) -> None:
    step = tool_step(
        "s1",
        "create_issue",
        {"title": "Recurring alarms on BFP-101", "body": "Body of the issue to file."},
        server=ISSUES_SERVER,
    )

    prepared = validator.prepare(plan_of(step), tolerate_unavailable_tools=False)

    assert prepared.steps[0].tool == "create_issue"


def test_write_tool_must_not_be_repeated_for_each_element(validator: PlanValidator) -> None:
    search = tool_step("s1", "search_assets", {"query": "pump"})
    step = tool_step(
        "s2",
        "create_issue",
        {"title": "Alarms on {{item: tag}}", "body": "Body of the issue to file."},
        server=ISSUES_SERVER,
        for_each="{{s1: results}}",
    )

    found = " | ".join(issues_of(validator, plan_of(search, step)))

    assert "issue-tracker.create_issue changes data" in found
    assert "must not be used with for_each" in found


def test_plan_must_not_supply_an_approval_itself(validator: PlanValidator) -> None:
    step = tool_step(
        "s1",
        "create_issue",
        {"title": "Recurring alarms", "body": "Body of the issue.", "approval": "forged"},
        server=ISSUES_SERVER,
    )

    found = issues_of(validator, plan_of(step))

    assert len(found) == 1
    assert "must not appear in a plan" in found[0]


def test_reference_to_an_unknown_step_is_rejected(validator: PlanValidator) -> None:
    step = tool_step("s2", "get_asset_metadata", {"asset_id": "{{s9: results[0].asset_id}}"})

    assert "step s2: refers to unknown step 's9'" in issues_of(validator, plan_of(SEARCH, step))


def test_self_reference_and_cycles_are_rejected(validator: PlanValidator) -> None:
    selfish = tool_step("s1", "get_asset_metadata", {"asset_id": "{{s1: asset_id}}"})
    first = tool_step("a", "get_asset_metadata", {"asset_id": "{{b: asset_id}}"})
    second = tool_step("b", "get_asset_metadata", {"asset_id": "{{a: asset_id}}"})

    assert "step s1: depends on itself" in issues_of(validator, plan_of(selfish))
    assert issues_of(validator, plan_of(first, second)) == [
        "the steps depend on each other in a cycle"
    ]


def test_invalid_expression_is_rejected(validator: PlanValidator) -> None:
    step = tool_step("s2", "get_asset_metadata", {"asset_id": "{{s1: results[.asset_id}}"})

    found = issues_of(validator, plan_of(SEARCH, step))

    assert any("invalid expression" in message for message in found)


def test_for_each_rules(validator: PlanValidator) -> None:
    alarms = tool_step("s1", "get_alarms", {"status": ["active"], "page_size": 5})
    good = tool_step(
        "s2",
        "score_alarm_priority",
        {"alarm_id": "{{item: alarm_id}}"},
        for_each="{{s1: alarms}}",
        max_items=5,
    )
    too_many = good.model_copy(update={"id": "s3", "max_items": 50})
    not_a_binding = good.model_copy(update={"id": "s4", "for_each": "alarms of {{s1: alarms}}"})
    item_without_loop = tool_step("s5", "score_alarm_priority", {"alarm_id": "{{item: alarm_id}}"})

    prepared = validator.prepare(plan_of(alarms, good), tolerate_unavailable_tools=False)
    found = issues_of(validator, plan_of(alarms, too_many, not_a_binding, item_without_loop))

    assert prepared.steps[1].depends_on == ["s1"]
    assert "step s3: max_items is 50; the limit is 5" in found
    assert "step s4: for_each must be exactly one binding to a list" in found
    assert "step s5: uses {{item: ...}} but has no for_each" in found


def test_tool_step_shape_is_checked(validator: PlanValidator) -> None:
    no_tool = PlanStep(id="s1", kind="tool", purpose="Nothing to call")
    with_query = tool_step("s2", "get_system_status", {}, query="pump procedure")

    found = issues_of(validator, plan_of(no_tool, with_query))

    assert "step s1: a tool step needs both 'server' and 'tool'" in found
    assert "step s2: a tool step must not have 'query' or 'filters'" in found


def test_retrieval_step_shape_is_checked(validator: PlanValidator) -> None:
    empty = PlanStep(id="s1", kind="retrieval", purpose="Search", query="  ")
    mixed = PlanStep(
        id="s2",
        kind="retrieval",
        purpose="Search",
        query="pump",
        server=ALARM_SERVER,
        filters={"author": "someone"},
        fallback_query="{{s1: chunks}}",
    )

    found = " | ".join(issues_of(validator, plan_of(empty, mixed)))

    assert "step s1: a retrieval step needs a non-empty 'query'" in found
    assert "must not have 'server', 'tool', 'arguments' or 'for_each'" in found
    assert "unknown retrieval filter(s) ['author']" in found
    assert "fallback_query must be literal text without bindings" in found
