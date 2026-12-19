"""The rule-based planner.

It classifies the request, extracts its entities, and builds a plan from the
playbook for that intent. No language model is involved, so the result is
deterministic. It is the planner in offline mode and the fallback when the
language-model planner cannot produce a valid plan.

Conversation memory fills in what a follow-up leaves unsaid: a request that
names no asset continues with the asset of the previous turn.
"""

from typing import Any

from copilot.domain.plan import GOAL_MAX_LENGTH, Plan, PlanStep, PlanTimeRange
from copilot.domain.record import ConversationContext, RunRecord
from copilot.planning import playbooks
from copilot.planning.base import Clarification, PlanningContext, PlanningOutcome, Recall
from copilot.planning.entities import Entities, extract_entities
from copilot.planning.intents import Classification, Intent, classify
from copilot.planning.playbooks import Scope
from copilot.planning.validator import PlanValidationError, PlanValidator
from opskit.logging import get_logger
from opskit.timeutil import to_iso

logger = get_logger(__name__)

PLANNER_NAME = "rule-based"

EXAMPLE_REQUESTS = [
    "Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the last 90 days",
    "Calculate operator response efficiency for SouthPlant over the last 60 days",
    "Identify the highest-priority active alarm at EastRefinery and prepare an escalation summary",
    "Analyse alarm floods in Unit 2 over the last 30 days",
]
_ASSET_INTENTS = frozenset({Intent.INVESTIGATE, Intent.RATIONALIZE})
_NEEDS_SCOPE = (
    "Which asset, unit or site should I look at? Name an asset such as 'Boiler Feed Pump 101', "
    "a unit such as 'Unit 2', or a site such as 'SouthPlant'."
)
_NEEDS_ASSET = "Which asset should I investigate? For example 'Boiler Feed Pump 101' or 'PGC-301'."
_NOTHING_TO_EXPLAIN = (
    "There is no earlier answer in this conversation to explain. Ask a question first."
)
_NOTHING_TO_CREATE = (
    "There is no drafted issue or work order in this conversation to create. Ask me to "
    "prepare one first."
)
_NOT_UNDERSTOOD = (
    "I can investigate alarms on an asset, calculate alarm KPIs, find the highest-priority "
    "alarm, analyse floods, review rationalization candidates, and look up procedures. "
    "What would you like to do?"
)


_NOT_PLANNABLE = (
    "I could not turn that request into a valid plan. Please rephrase it, for example as "
    "one of the following."
)
_ELLIPSIS = "..."


def _goal(message: str) -> str:
    """Return the request as the plan's goal, shortened to what a goal may hold."""
    text = message.strip()
    if len(text) <= GOAL_MAX_LENGTH:
        return text
    return text[: GOAL_MAX_LENGTH - len(_ELLIPSIS)].rstrip() + _ELLIPSIS


class RuleBasedPlanner:
    """Builds plans from intent rules and playbooks."""

    def __init__(self, validator: PlanValidator, *, max_fan_out: int) -> None:
        self._validator = validator
        self._max_fan_out = max_fan_out

    async def plan(self, context: PlanningContext) -> PlanningOutcome:
        """Return a plan, a clarification, or a recall for the request.

        A request the playbooks cannot turn into a valid plan is answered with
        a clarification. This planner is the last resort, so it never raises
        for something a person typed.
        """
        try:
            return self._plan(context)
        except PlanValidationError as error:
            logger.warning("rule_plan_rejected", issues=[str(issue) for issue in error.issues])
            return Clarification(_NOT_PLANNABLE, EXAMPLE_REQUESTS)

    def _plan(self, context: PlanningContext) -> PlanningOutcome:
        classification = classify(context.message)
        entities = extract_entities(context.message, context.now)
        conversation = context.conversation

        if classification.intent in (Intent.EXPLAIN_TRACE, Intent.EXPLAIN_EVIDENCE):
            if conversation.last_run is None:
                return Clarification(_NOTHING_TO_EXPLAIN, EXAMPLE_REQUESTS)
            if classification.intent is Intent.EXPLAIN_TRACE:
                return Recall("trace")
            return Recall("evidence")
        if classification.intent is Intent.CONFIRM_WRITE:
            return self._confirm_write(context, conversation.recent_runs)
        if classification.intent is Intent.UNKNOWN:
            interpreted = self._interpret_unknown(context.message, entities)
            if interpreted is None:
                return Clarification(_NOT_UNDERSTOOD, EXAMPLE_REQUESTS)
            classification = interpreted

        assumptions: list[str] = []
        scope = self._scope(classification.intent, entities, conversation, assumptions)
        steps = self._steps(classification, entities, scope, context.message)
        if isinstance(steps, Clarification):
            return steps
        if not entities.window.explicit and classification.intent is not Intent.KNOWLEDGE:
            assumptions.append("No period was given, so the last 30 days are used.")
        assumptions.append(
            f"Periods are relative to {to_iso(context.now)}, taken from {context.now_source}."
        )
        return self._prepare(
            Plan(
                intent=classification.intent.value,
                goal=_goal(context.message),
                planner=PLANNER_NAME,
                steps=steps,
                assumptions=assumptions,
                time_range=PlanTimeRange(
                    start_time=entities.window.start, end_time=entities.window.end
                ),
            )
        )

    # --- building blocks ----------------------------------------------------

    def _interpret_unknown(self, message: str, entities: Entities) -> Classification | None:
        """Make the best of a request no intent rule matched.

        A request that names an asset is taken as an investigation of it. Any
        other question is searched for in the documents; if they have nothing
        to say, the answer will state that. Everything else needs clarifying.
        """
        if entities.asset_query is not None:
            return Classification(Intent.INVESTIGATE, False, False)
        if message.rstrip().endswith("?"):
            return Classification(Intent.KNOWLEDGE, False, False)
        return None

    def _steps(
        self, classification: Classification, entities: Entities, scope: Scope, message: str
    ) -> list[PlanStep] | Clarification:
        intent = classification.intent
        if intent is Intent.KNOWLEDGE:
            return playbooks.knowledge(message)
        if intent is Intent.KPI:
            return playbooks.kpi(entities, scope)
        if intent is Intent.FLOOD:
            if scope.site is None and scope.unit is None:
                return Clarification(_NEEDS_SCOPE, EXAMPLE_REQUESTS)
            return playbooks.flood(entities, scope)
        if intent is Intent.PRIORITIZE:
            steps = playbooks.prioritize(scope, self._max_fan_out)
            if classification.wants_work_order:
                steps.append(
                    playbooks.work_order_draft(
                        "{{top: alarm_id}}", "{{top: tag}}", "{{top: asset_name}}"
                    )
                )
            return steps
        if intent is Intent.RATIONALIZE:
            return playbooks.rationalize(entities, scope)
        if scope.asset_query is None:
            return Clarification(_NEEDS_ASSET, EXAMPLE_REQUESTS)
        steps = playbooks.investigate(entities, scope)
        if classification.wants_issue:
            steps.append(playbooks.issue_draft(entities))
        if classification.wants_work_order:
            steps.append(
                playbooks.work_order_draft(
                    "{{latest: alarms[0].alarm_id}}", playbooks.ASSET_TAG, playbooks.ASSET_NAME
                )
            )
        return steps

    def _scope(
        self,
        intent: Intent,
        entities: Entities,
        conversation: ConversationContext,
        assumptions: list[str],
    ) -> Scope:
        """Combine what the request names with what the conversation remembers.

        Memory is consulted only for intents that are about one asset, and
        only when the request names no asset, site or unit of its own.
        """
        scope = Scope(entities.asset_query, entities.site, entities.unit)
        remembered = conversation.memory.asset if conversation.memory is not None else None
        if intent in _ASSET_INTENTS and scope.is_empty() and remembered is not None:
            assumptions.append(
                f"No asset was named, so the asset of the previous turn is used: "
                f"{remembered.asset_name} ({remembered.tag})."
            )
            return Scope(remembered.tag, None, None)
        return scope

    def _confirm_write(
        self, context: PlanningContext, recent_runs: list[RunRecord]
    ) -> PlanningOutcome:
        """Turn "create it" into a plan with the one write most recently drafted.

        The plan repeats the drafted content literally. The executor will not
        run it; it raises an approval request that shows these exact arguments.
        """
        arguments = _drafted_write(recent_runs)
        if arguments is None:
            return Clarification(_NOTHING_TO_CREATE, EXAMPLE_REQUESTS)
        server, tool_name, tool_arguments = arguments
        return self._prepare(
            Plan(
                intent=Intent.CONFIRM_WRITE.value,
                goal=_goal(context.message),
                planner=PLANNER_NAME,
                steps=[
                    playbooks.tool(
                        "write",
                        server,
                        tool_name,
                        "Create what was drafted earlier in this conversation, after approval",
                        tool_arguments,
                    )
                ],
                assumptions=["The most recent draft of this conversation is used unchanged."],
            )
        )

    def _prepare(self, plan: Plan) -> Plan:
        return self._validator.prepare(plan, tolerate_unavailable_tools=True)


def _drafted_write(recent_runs: list[RunRecord]) -> tuple[str, str, dict[str, Any]] | None:
    """Find the most recent draft of the conversation and the write that files it."""
    steps = [step for run in reversed(recent_runs) for step in reversed(run.steps)]
    for step in steps:
        if step.status != "completed" or not isinstance(step.output, dict):
            continue
        output = step.output
        if step.tool == "draft_issue":
            return (
                playbooks.ISSUES,
                "create_issue",
                {"title": output["title"], "body": output["body"], "labels": output["labels"]},
            )
        if step.tool == "draft_work_order":
            draft = {
                key: value
                for key, value in output["draft"].items()
                if key != "asset_name" and value is not None
            }
            return playbooks.MAINTENANCE, "create_work_order", draft
    return None
