"""Tests for the language-model planner: validation, correction and fallback."""

from datetime import UTC, datetime
from typing import Any

import pytest

from copilot.domain.plan import Plan
from copilot.domain.record import ConversationContext, RunRecord
from copilot.llm.base import LlmUnavailableError
from copilot.planning.base import (
    Clarification,
    PlanningContext,
    PlanningFailedError,
    PlanningOutcome,
    Recall,
)
from copilot.planning.llm_planner import (
    SYSTEM_PROMPT,
    ConfirmedWritePlanner,
    FallbackPlanner,
    LlmPlanner,
    build_user_prompt,
)
from copilot.planning.validator import PlanValidator
from copilot.registry.registry import ToolRegistry
from support.llm import ScriptedLlm
from support.toy import PLANT, RECORDS

NOW = datetime(2026, 7, 1, tzinfo=UTC)

VALID_PLAN: dict[str, Any] = {
    "kind": "plan",
    "intent": "investigate_alarms",
    "goal": "Investigate the pump and its history.",
    "assumptions": ["The last 30 days are used."],
    "time_range": {"start_time": "2026-06-01T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"},
    "steps": [
        {"id": "s1", "kind": "tool", "purpose": "Find the pump", "server": PLANT, "tool": "find",
         "arguments": {"query": "pump"}},
        {"id": "s2", "kind": "tool", "purpose": "Read its history", "server": RECORDS,
         "tool": "history", "arguments": {"tag": "{{s1: results[0].tag}}"}},
        {"id": "s3", "kind": "retrieval", "purpose": "Find the procedure",
         "query": "{{s1: results[0].kind}} operating procedure",
         "fallback_query": "pump operating procedure"},
    ],
}  # fmt: skip
UNKNOWN_TOOL_PLAN = {
    **VALID_PLAN,
    "steps": [
        {"id": "s1", "kind": "tool", "purpose": "Delete", "server": PLANT, "tool": "erase_plant",
         "arguments": {}}
    ],
}  # fmt: skip


def context(
    registry: ToolRegistry, message: str = "Investigate the pump", *, with_history: bool = False
) -> PlanningContext:
    last_run = (
        RunRecord(
            run_id="run-0",
            conversation_id="conv-1",
            request_id="req-0",
            trace_id="trace-0",
            message="Investigate the pump",
            mode="llm",
            status="completed",
            created_at=NOW,
            duration_ms=1.0,
        )
        if with_history
        else None
    )
    return PlanningContext(
        message=message,
        now=NOW,
        now_source="the alarm management system",
        conversation=ConversationContext(conversation_id="conv-1", last_run=last_run),
        catalog=registry.catalog(),
    )


def planner(llm: ScriptedLlm, validator: PlanValidator, corrections: int = 2) -> LlmPlanner:
    return LlmPlanner(llm, validator, max_corrections=corrections)


@pytest.mark.anyio
async def test_valid_plan_is_accepted_and_prepared(
    toy_registry: ToolRegistry, toy_validator: PlanValidator
) -> None:
    llm = ScriptedLlm(VALID_PLAN)

    plan = await planner(llm, toy_validator).plan(context(toy_registry))

    assert isinstance(plan, Plan)
    assert plan.planner == "llm"
    assert plan.intent == "investigate_alarms"
    assert [step.id for step in plan.steps] == ["s1", "s2", "s3"]
    assert plan.steps[1].depends_on == ["s1"]
    assert plan.steps[1].server == RECORDS
    assert plan.time_range is not None
    assert llm.calls[0][0] == "planning"
    assert len(llm.calls) == 1


@pytest.mark.anyio
async def test_invalid_plan_is_sent_back_with_the_reasons_and_then_accepted(
    toy_registry: ToolRegistry, toy_validator: PlanValidator
) -> None:
    llm = ScriptedLlm(UNKNOWN_TOOL_PLAN, VALID_PLAN)

    plan = await planner(llm, toy_validator).plan(context(toy_registry))

    assert isinstance(plan, Plan)
    assert len(llm.calls) == 2
    correction = llm.prompt(1)
    assert "That reply cannot be used" in correction
    assert "has no tool named 'erase_plant'" in correction
    assert "plant.find" in correction
    roles = [message.role for message in llm.calls[1][1]]
    assert roles == ["system", "user", "assistant", "user"]


@pytest.mark.anyio
async def test_schema_violations_and_unknown_fields_are_corrected(
    toy_registry: ToolRegistry, toy_validator: PlanValidator
) -> None:
    bad_arguments = {
        **VALID_PLAN,
        "steps": [
            {"id": "s1", "kind": "tool", "purpose": "Find", "server": PLANT, "tool": "find",
             "arguments": {"query": ""}}
        ],
    }  # fmt: skip
    unknown_field = {**VALID_PLAN, "execute_shell": "rm -rf /"}
    llm = ScriptedLlm(bad_arguments, unknown_field, VALID_PLAN)

    plan = await planner(llm, toy_validator).plan(context(toy_registry))

    assert isinstance(plan, Plan)
    assert "plant.find query" in llm.prompt(1)
    assert "execute_shell: Extra inputs are not permitted" in llm.prompt(2)


@pytest.mark.anyio
async def test_planning_fails_when_corrections_are_used_up(
    toy_registry: ToolRegistry, toy_validator: PlanValidator
) -> None:
    llm = ScriptedLlm(UNKNOWN_TOOL_PLAN, UNKNOWN_TOOL_PLAN, UNKNOWN_TOOL_PLAN)

    with pytest.raises(PlanningFailedError, match="no valid plan after corrections"):
        await planner(llm, toy_validator, corrections=2).plan(context(toy_registry))

    assert len(llm.calls) == 3


@pytest.mark.anyio
async def test_model_failure_is_a_planning_failure(
    toy_registry: ToolRegistry, toy_validator: PlanValidator
) -> None:
    llm = ScriptedLlm(LlmUnavailableError("The language model could not be reached."))

    with pytest.raises(PlanningFailedError, match="language model failed"):
        await planner(llm, toy_validator).plan(context(toy_registry))


@pytest.mark.anyio
async def test_clarification_is_returned(
    toy_registry: ToolRegistry, toy_validator: PlanValidator
) -> None:
    llm = ScriptedLlm(
        {"kind": "clarification", "question": "Which pump?", "suggestions": ["BFP-101"] * 6}
    )

    outcome = await planner(llm, toy_validator).plan(context(toy_registry))

    assert outcome == Clarification("Which pump?", ["BFP-101"] * 4)


@pytest.mark.anyio
async def test_recall_needs_a_previous_answer(
    toy_registry: ToolRegistry, toy_validator: PlanValidator
) -> None:
    recall = {"kind": "recall", "target": "trace"}

    with_history = await planner(ScriptedLlm(recall), toy_validator).plan(
        context(toy_registry, with_history=True)
    )
    llm = ScriptedLlm(recall, VALID_PLAN)
    without_history = await planner(llm, toy_validator).plan(context(toy_registry))

    assert with_history == Recall("trace")
    assert isinstance(without_history, Plan)
    assert "there is no previous answer to recall" in llm.prompt(1)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "reply",
    [
        {"kind": "essay", "text": "Here is what I think."},
        {"kind": "clarification", "question": "  "},
        {"kind": "recall", "target": "everything"},
        {"kind": "clarification", "question": "Which asset?", "suggestions": 5},
        {"kind": "clarification", "question": "Which asset?", "suggestions": "try BFP-101"},
        {"kind": "plan", "intent": "x", "goal": "y", "steps": 7},
    ],
)
async def test_malformed_replies_are_rejected(
    toy_registry: ToolRegistry, toy_validator: PlanValidator, reply: dict[str, Any]
) -> None:
    llm = ScriptedLlm(reply, VALID_PLAN)

    outcome = await planner(llm, toy_validator).plan(context(toy_registry, with_history=True))

    assert isinstance(outcome, Plan)
    assert len(llm.calls) == 2


def test_prompt_contains_the_discovered_tools_and_the_reference_time(
    toy_registry: ToolRegistry,
) -> None:
    prompt = build_user_prompt(context(toy_registry, "Investigate the pump", with_history=True))

    assert "REQUEST\nInvestigate the pump" in prompt
    assert "NOW\n2026-07-01T00:00:00Z (from the alarm management system)" in prompt
    assert '"server": "plant"' in prompt
    assert '"tool": "write_note"' in prompt
    assert '"requires_approval": true' in prompt
    assert '"input_schema"' in prompt
    assert '"previous_request": "Investigate the pump"' in prompt
    assert "asset_classes" in prompt


def test_system_prompt_states_the_safety_rules() -> None:
    assert "Never invent a tool" in SYSTEM_PROMPT
    assert 'Never include an "approval" argument' in SYSTEM_PROMPT
    assert "{{step_id: expression}}" in SYSTEM_PROMPT


class FixedPlanner:
    """A planner that returns one prepared outcome, or raises."""

    def __init__(self, outcome: PlanningOutcome | Exception) -> None:
        self._outcome = outcome

    async def plan(self, _context: PlanningContext) -> PlanningOutcome:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


@pytest.mark.anyio
async def test_fallback_planner_is_used_when_the_primary_fails(
    toy_registry: ToolRegistry,
) -> None:
    rule_plan = Plan(intent="investigate_alarms", goal="g", assumptions=["Last 30 days."])
    primary_plan = Plan(intent="from_model", goal="g", planner="llm")

    failed = await FallbackPlanner(
        FixedPlanner(PlanningFailedError("no valid plan")), FixedPlanner(rule_plan)
    ).plan(context(toy_registry))
    worked = await FallbackPlanner(FixedPlanner(primary_plan), FixedPlanner(rule_plan)).plan(
        context(toy_registry)
    )
    clarified = await FallbackPlanner(
        FixedPlanner(PlanningFailedError("down")), FixedPlanner(Clarification("Which asset?"))
    ).plan(context(toy_registry))

    assert isinstance(failed, Plan)
    assert failed.intent == "investigate_alarms"
    assert failed.assumptions[0].startswith("The language model did not produce a valid plan")
    assert failed.assumptions[1] == "Last 30 days."
    assert worked == primary_plan
    assert clarified == Clarification("Which asset?")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Yes, create the issue", "deterministic"),
        ("Go ahead and create it", "deterministic"),
        ("Investigate the pump", "model"),
    ],
)
async def test_confirming_a_drafted_write_never_goes_to_the_model(
    toy_registry: ToolRegistry, message: str, expected: str
) -> None:
    class Named:
        def __init__(self, name: str) -> None:
            self.name = name

        async def plan(self, _context: PlanningContext) -> PlanningOutcome:
            return Clarification(self.name)

    router = ConfirmedWritePlanner(Named("deterministic"), Named("model"))

    outcome = await router.plan(context(toy_registry, message))

    assert isinstance(outcome, Clarification)
    assert outcome.question == expected
