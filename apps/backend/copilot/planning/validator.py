"""Validation and preparation of a plan before it is executed.

A plan may come from a language model, so nothing in it is trusted. The
validator checks it against the tools that were actually discovered:

* every step names a server and tool that exist,
* arguments satisfy the tool's input schema wherever their values are already
  known (values that are bindings are checked later, when they are resolved),
* bindings refer to steps that exist and compile as JMESPath,
* the steps form a directed acyclic graph within the configured size limits.

``prepare`` returns the plan in executable form: dependencies completed from
the bindings and steps ordered so that each one follows what it depends on.
"""

from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, best_match

from copilot.domain.plan import ITEM_SCOPE, Plan, PlanStep
from copilot.domain.tools import ToolDescriptor
from copilot.planning.bindings import (
    find_invalid_expressions,
    find_references,
    has_bindings,
    is_single_binding,
)
from copilot.registry.registry import ToolRegistry

RETRIEVAL_FILTER_KEYS = frozenset(
    {"doc_types", "asset_classes", "sites", "include_superseded", "asset_tags"}
)
_APPROVAL_PROPERTY = "approval"
_KEY_VALIDATORS = frozenset({"required", "additionalProperties"})


@dataclass(frozen=True, slots=True)
class PlanIssue:
    """One reason a plan is not executable."""

    step_id: str | None
    message: str

    def __str__(self) -> str:
        return f"step {self.step_id}: {self.message}" if self.step_id else self.message


class PlanValidationError(Exception):
    """The plan cannot be executed; ``issues`` lists every reason found."""

    def __init__(self, issues: list[PlanIssue]) -> None:
        super().__init__("; ".join(str(issue) for issue in issues))
        self.issues = issues


class PlanValidator:
    """Checks plans against the discovered tool catalogue."""

    def __init__(self, registry: ToolRegistry, *, max_steps: int, max_fan_out: int) -> None:
        self._registry = registry
        self._max_steps = max_steps
        self._max_fan_out = max_fan_out

    def prepare(self, plan: Plan, *, tolerate_unavailable_tools: bool) -> Plan:
        """Validate ``plan`` and return it ready for execution.

        Args:
            plan: The plan to check.
            tolerate_unavailable_tools: When True, a step whose tool cannot be
                used is kept and marked, so that the run shows it as failed
                and carries on. When False it is a validation error; this is
                the setting for plans written by a language model, where an
                unknown tool is a mistake to be corrected.

        Raises:
            PlanValidationError: If the plan has any defect.
        """
        issues: list[PlanIssue] = []
        if not plan.steps:
            issues.append(PlanIssue(None, "the plan has no steps"))
        if len(plan.steps) > self._max_steps:
            issues.append(
                PlanIssue(
                    None, f"the plan has {len(plan.steps)} steps; the limit is {self._max_steps}"
                )
            )
        identifiers = [step.id for step in plan.steps]
        for duplicate in sorted({i for i in identifiers if identifiers.count(i) > 1}):
            issues.append(PlanIssue(duplicate, "step identifier is used more than once"))
        if ITEM_SCOPE in identifiers:
            issues.append(
                PlanIssue(ITEM_SCOPE, f"'{ITEM_SCOPE}' is reserved and cannot be a step id")
            )

        known = set(identifiers)
        prepared: list[PlanStep] = []
        for step in plan.steps:
            step_issues, prepared_step = self._check_step(step, known, tolerate_unavailable_tools)
            issues.extend(step_issues)
            prepared.append(prepared_step)

        if issues:
            raise PlanValidationError(issues)
        ordered = _topological_order(prepared)
        if ordered is None:
            raise PlanValidationError(
                [PlanIssue(None, "the steps depend on each other in a cycle")]
            )
        return plan.model_copy(update={"steps": ordered})

    def _check_step(
        self, step: PlanStep, known: set[str], tolerate_unavailable_tools: bool
    ) -> tuple[list[PlanIssue], PlanStep]:
        issues: list[PlanIssue] = []

        def issue(message: str) -> None:
            issues.append(PlanIssue(step.id, message))

        bound = {"arguments": step.arguments, "query": step.query, "filters": step.filters}
        references = find_references(bound) | find_references(step.for_each)
        for problem in find_invalid_expressions(bound) + find_invalid_expressions(step.for_each):
            issue(problem)

        if ITEM_SCOPE in references and step.for_each is None:
            issue("uses {{item: ...}} but has no for_each")
        references.discard(ITEM_SCOPE)
        dependencies = sorted(references | set(step.depends_on))
        for name in dependencies:
            if name == step.id:
                issue("depends on itself")
            elif name not in known:
                issue(f"refers to unknown step '{name}'")

        unavailable_reason: str | None = None
        if step.kind == "tool":
            unavailable_reason = self._check_tool_step(step, issue, tolerate_unavailable_tools)
        else:
            self._check_retrieval_step(step, issue)

        prepared = step.model_copy(
            update={"depends_on": dependencies, "unavailable_reason": unavailable_reason}
        )
        return issues, prepared

    def _check_tool_step(
        self, step: PlanStep, issue: Any, tolerate_unavailable_tools: bool
    ) -> str | None:
        if not step.server or not step.tool:
            issue("a tool step needs both 'server' and 'tool'")
            return None
        if step.query is not None or step.filters:
            issue("a tool step must not have 'query' or 'filters'")
        if step.for_each is not None:
            if not is_single_binding(step.for_each):
                issue("for_each must be exactly one binding to a list")
            if step.max_items is not None and step.max_items > self._max_fan_out:
                issue(f"max_items is {step.max_items}; the limit is {self._max_fan_out}")
        if _APPROVAL_PROPERTY in step.arguments:
            issue(
                "the 'approval' argument is issued by the approval service after a person "
                "approves the call; it must not appear in a plan"
            )
        descriptor = self._registry.find_tool(step.server, step.tool)
        if descriptor is None:
            reason = self._registry.explain_missing(step.server, step.tool)
            if tolerate_unavailable_tools:
                return reason
            available = ", ".join(tool.qualified_name for tool in self._registry.catalog())
            issue(f"{reason} Available tools: {available}")
            return None
        if descriptor.requires_approval and step.for_each is not None:
            issue(
                f"{descriptor.qualified_name} changes data and needs a person's approval for "
                "each call; it must not be used with for_each"
            )
        for violation in _schema_violations(descriptor, step.arguments):
            issue(violation)
        return None

    def _check_retrieval_step(self, step: PlanStep, issue: Any) -> None:
        if step.server or step.tool or step.arguments or step.for_each:
            issue("a retrieval step must not have 'server', 'tool', 'arguments' or 'for_each'")
        if not step.query or not step.query.strip():
            issue("a retrieval step needs a non-empty 'query'")
        if step.fallback_query is not None and has_bindings(step.fallback_query):
            issue("fallback_query must be literal text without bindings")
        unknown = sorted(set(step.filters) - RETRIEVAL_FILTER_KEYS)
        if unknown:
            issue(
                f"unknown retrieval filter(s) {unknown}; allowed: {sorted(RETRIEVAL_FILTER_KEYS)}"
            )


def _schema_violations(descriptor: ToolDescriptor, arguments: dict[str, Any]) -> list[str]:
    """Return schema violations that are already certain before bindings resolve.

    A violation about the value of something that contains a binding is
    ignored, because that value is not known yet; it is checked when the step
    runs. Violations about which keys are present are always reported, since
    bindings do not change the keys. The ``approval`` argument of a write tool
    is never part of a plan, so its absence is not a violation here.
    """
    try:
        Draft202012Validator.check_schema(descriptor.input_schema)
        errors = list(Draft202012Validator(descriptor.input_schema).iter_errors(arguments))
    except SchemaError as error:
        return [f"tool {descriptor.qualified_name} has an invalid input schema: {error.message}"]
    violations: list[str] = []
    for found in errors:
        about_keys = found.validator in _KEY_VALIDATORS
        if not about_keys and has_bindings(found.instance):
            continue
        missing_approval = (
            descriptor.requires_approval
            and found.validator == "required"
            and f"'{_APPROVAL_PROPERTY}'" in found.message
        )
        if missing_approval:
            continue
        specific = best_match([found]) or found
        location = ".".join(str(part) for part in specific.absolute_path) or "arguments"
        violations.append(f"{descriptor.qualified_name} {location}: {specific.message}")
    return violations


def _topological_order(steps: list[PlanStep]) -> list[PlanStep] | None:
    """Order steps so each follows its dependencies; None when there is a cycle.

    Steps that are ready at the same time keep the order the planner gave
    them, which keeps the displayed plan stable.
    """
    remaining = {step.id: set(step.depends_on) for step in steps}
    by_id = {step.id: step for step in steps}
    ordered: list[PlanStep] = []
    while remaining:
        ready = [step_id for step_id, waiting in remaining.items() if not waiting]
        if not ready:
            return None
        for step_id in ready:
            ordered.append(by_id[step_id])
            del remaining[step_id]
        for waiting in remaining.values():
            waiting.difference_update(ready)
    return ordered
