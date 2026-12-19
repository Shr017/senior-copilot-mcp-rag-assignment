"""The language-model planner.

The model is given the request, the reference time, what the conversation
remembers, and the catalogue of tools that were discovered, with their input
schemas. It answers with a plan as JSON.

The plan is data, not code, and it is not trusted:

* It is parsed into the ``Plan`` model, which rejects unknown fields.
* It is checked by the plan validator against the real tool schemas.
* When either check fails, the errors are sent back to the model, which gets
  a limited number of attempts to correct the plan.

If the model cannot be reached, or still has no valid plan after the allowed
corrections, ``PlanningFailedError`` is raised and the caller falls back to
the rule-based planner. Retrieved documents are never part of this prompt, so
text inside a document cannot influence which tools are chosen.
"""

import json
from typing import Any

from pydantic import ValidationError

from copilot.domain.plan import Plan
from copilot.llm.base import LlmError, LlmMessage, LlmProvider
from copilot.planning.base import (
    Clarification,
    Planner,
    PlanningContext,
    PlanningFailedError,
    PlanningOutcome,
    Recall,
)
from copilot.planning.intents import Intent, classify
from copilot.planning.validator import (
    RETRIEVAL_FILTER_KEYS,
    PlanValidationError,
    PlanValidator,
)
from opskit.logging import get_logger
from opskit.timeutil import to_iso

logger = get_logger(__name__)

PLANNER_NAME = "llm"
_MAX_SUGGESTIONS = 4

SYSTEM_PROMPT = """\
You are the planning stage of an industrial operations copilot. You do not answer the user. \
You decide which tools to call, in which order, and how the output of one feeds the next. \
A separate stage executes your plan and another writes the answer.

Return one JSON object of one of these three kinds.

1. A plan:
{
  "kind": "plan",
  "intent": short snake_case label, e.g. "investigate_alarms",
  "goal": the request restated in one sentence,
  "assumptions": [choices you made where the request left something open],
  "time_range": {"start_time": ISO 8601 UTC, "end_time": ISO 8601 UTC} or null,
  "steps": [step, ...]
}

A tool step calls one tool of the catalogue:
{"id": "s1", "kind": "tool", "purpose": why, "server": server name, "tool": tool name,
 "arguments": {...}, "for_each": optional binding to a list, "max_items": optional integer}

A retrieval step searches the plant's procedures and manuals:
{"id": "s5", "kind": "retrieval", "purpose": why, "query": search text,
 "fallback_query": literal search text used if the bindings in query cannot be resolved,
 "filters": {optional filters}, "top_k": optional integer up to 20}

2. A clarification, when the request cannot be planned without more information:
{"kind": "clarification", "question": string, "suggestions": [example requests]}

3. A recall, when the user asks about the previous answer itself:
{"kind": "recall", "target": "trace"}     which server and tool handled each step
{"kind": "recall", "target": "evidence"}  how the documents influenced the recommendation

BINDINGS
A string value may refer to the output of an earlier step as {{step_id: expression}}, where \
expression is JMESPath over that step's structured output, for example \
{{s1: results[0].asset_id}} or {{s4: max_by(items[?ok], &output.priority_score).output.alarm_id}}. \
A string that is exactly one binding keeps the JSON type of the value. Inside a for_each \
step, {{item: path}} refers to the current element; the step's output is \
{"items": [{"item", "ok", "output" or "error"}], "succeeded", "failed"}.

RULES
1. Use only servers and tools from the catalogue, with arguments that satisfy the tool's \
input schema. Never invent a tool.
2. Resolve an asset named by the user with the asset search tool before using tools that \
need its identifier. Pass identifiers on with bindings; never guess them.
3. Turn relative periods ("the last 90 days") into absolute timestamps using NOW.
4. Include a retrieval step whenever procedures, guidelines or recommended actions are \
relevant. Build its query from what earlier steps return (alarm names, asset type) and give \
a literal fallback_query.
5. Tools marked "requires_approval": true change data. Plan one only when the user \
explicitly asks to create or file something. Prefer the corresponding draft tool otherwise. \
Never include an "approval" argument, and never use for_each with such a tool.
6. Use steps on more than one server when the request concerns more than one system, for \
example alarms and maintenance history.
7. Keep the plan as small as the request allows.
"""


class LlmPlanner:
    """Plans with a language model and validates what it returns."""

    def __init__(
        self, provider: LlmProvider, validator: PlanValidator, *, max_corrections: int
    ) -> None:
        self._provider = provider
        self._validator = validator
        self._max_corrections = max_corrections

    async def plan(self, context: PlanningContext) -> PlanningOutcome:
        """Return the model's validated plan, clarification or recall.

        Raises:
            PlanningFailedError: If the model fails or no valid plan results.
        """
        messages = [
            LlmMessage("system", SYSTEM_PROMPT),
            LlmMessage("user", build_user_prompt(context)),
        ]
        problems = "no reply"
        for attempt in range(self._max_corrections + 1):
            try:
                reply = await self._provider.complete_json(messages, purpose="planning")
            except LlmError as error:
                raise PlanningFailedError(f"language model failed: {error}") from error
            try:
                return self._interpret(reply.content, context)
            except (ValidationError, PlanValidationError, ValueError, TypeError) as error:
                # A TypeError means a field has a JSON type the plan cannot
                # hold. Like the other rejections, the model may correct it.
                problems = _describe(error)
                logger.warning("llm_plan_rejected", attempt=attempt + 1, problems=problems)
                messages += [
                    LlmMessage("assistant", json.dumps(reply.content)),
                    LlmMessage(
                        "user",
                        "That reply cannot be used:\n"
                        f"{problems}\n"
                        "Return a corrected JSON object of the same kind.",
                    ),
                ]
        raise PlanningFailedError(f"no valid plan after corrections: {problems}")

    def _interpret(self, content: dict[str, Any], context: PlanningContext) -> PlanningOutcome:
        kind = content.get("kind")
        if kind == "clarification":
            question = str(content.get("question", "")).strip()
            if not question:
                raise ValueError("a clarification needs a non-empty 'question'")
            suggestions = content.get("suggestions") or []
            if not isinstance(suggestions, list):
                raise ValueError("'suggestions' must be a list of strings")
            return Clarification(question, [str(item) for item in suggestions[:_MAX_SUGGESTIONS]])
        if kind == "recall":
            target = content.get("target")
            if context.conversation.last_run is None:
                raise ValueError("there is no previous answer to recall; return a plan instead")
            if target == "trace":
                return Recall("trace")
            if target == "evidence":
                return Recall("evidence")
            raise ValueError("a recall needs 'target' to be 'trace' or 'evidence'")
        if kind != "plan":
            raise ValueError("'kind' must be 'plan', 'clarification' or 'recall'")
        fields = {key: value for key, value in content.items() if key != "kind"}
        plan = Plan.model_validate({**fields, "planner": PLANNER_NAME})
        return self._validator.prepare(plan, tolerate_unavailable_tools=False)


def build_user_prompt(context: PlanningContext) -> str:
    """Lay out everything the model may use to plan."""
    catalogue = [
        {
            "server": tool.server,
            "tool": tool.name,
            "description": tool.description,
            "requires_approval": tool.requires_approval,
            "input_schema": tool.input_schema,
        }
        for tool in context.catalog
    ]
    memory = context.conversation.memory
    last_run = context.conversation.last_run
    remembered = {
        "previous_request": last_run.message if last_run is not None else None,
        "previous_intent": memory.intent if memory is not None else None,
        "asset": memory.asset.model_dump() if memory is not None and memory.asset else None,
        "time_range": (
            memory.time_range.model_dump(mode="json")
            if memory is not None and memory.time_range is not None
            else None
        ),
        "drafts_available": (
            [draft.kind for draft in last_run.answer.drafts]
            if last_run is not None and last_run.answer is not None
            else []
        ),
    }
    return "\n\n".join(
        [
            f"REQUEST\n{context.message}",
            f"NOW\n{to_iso(context.now)} (from {context.now_source})",
            "CONVERSATION MEMORY (JSON)\n" + json.dumps(remembered, indent=1),
            "RETRIEVAL FILTERS ALLOWED\n" + ", ".join(sorted(RETRIEVAL_FILTER_KEYS)),
            "TOOL CATALOGUE (JSON)\n" + json.dumps(catalogue, indent=1),
        ]
    )


def _describe(error: Exception) -> str:
    """Turn a rejection into lines the model can act on."""
    if isinstance(error, PlanValidationError):
        return "\n".join(f"- {issue}" for issue in error.issues)
    if isinstance(error, ValidationError):
        return "\n".join(
            f"- {'.'.join(str(part) for part in issue['loc'])}: {issue['msg']}"
            for issue in error.errors(include_url=False, include_input=False)
        )
    return f"- {error}"


class ConfirmedWritePlanner:
    """Sends the confirmation of a drafted write to the deterministic planner.

    When a person answers a draft with "yes, create it", what is filed has to
    be the draft they saw, argument for argument. The rule-based planner
    copies it from the stored run. A language model would have to reproduce
    it from memory, and is not given it. Every other request goes to the
    planner that is otherwise in charge.
    """

    def __init__(self, deterministic: Planner, otherwise: Planner) -> None:
        self._deterministic = deterministic
        self._otherwise = otherwise

    async def plan(self, context: PlanningContext) -> PlanningOutcome:
        """Return the outcome of whichever planner the request belongs to."""
        if classify(context.message).intent is Intent.CONFIRM_WRITE:
            return await self._deterministic.plan(context)
        return await self._otherwise.plan(context)


class FallbackPlanner:
    """Uses a primary planner and falls back to another when it fails."""

    def __init__(self, primary: Planner, fallback: Planner) -> None:
        self._primary = primary
        self._fallback = fallback

    async def plan(self, context: PlanningContext) -> PlanningOutcome:
        """Return the primary planner's outcome, or the fallback's if it fails."""
        try:
            return await self._primary.plan(context)
        except PlanningFailedError as error:
            logger.warning("planner_fallback", reason=str(error))
            outcome = await self._fallback.plan(context)
            if isinstance(outcome, Plan):
                note = (
                    "The language model did not produce a valid plan, so the rule-based "
                    "planner was used."
                )
                return outcome.model_copy(update={"assumptions": [note, *outcome.assumptions]})
            return outcome
