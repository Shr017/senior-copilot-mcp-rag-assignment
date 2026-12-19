"""The plan: a directed acyclic graph of tool calls and retrieval steps.

A planner produces a plan, the validator checks it against the discovered tool
schemas, and the executor runs it. Because a plan is plain data it can be
shown to the user, stored, and tested without running anything.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

type StepKind = Literal["tool", "retrieval"]
type PlannerName = Literal["llm", "rule-based", "memory"]

STEP_ID_PATTERN = r"^[a-z][a-z0-9_]{0,31}$"
ITEM_SCOPE = "item"


GOAL_MAX_LENGTH = 500


class PlanTimeRange(BaseModel):
    """The absolute period a plan analyses."""

    model_config = ConfigDict(extra="forbid")

    start_time: datetime
    end_time: datetime


class PlanStep(BaseModel):
    """One step of a plan.

    A ``tool`` step calls one MCP tool. A ``retrieval`` step searches the
    document corpus. String values anywhere in ``arguments``, ``query``,
    ``filters`` and ``for_each`` may contain bindings of the form
    ``{{step_id: jmespath}}`` that are resolved from the outputs of earlier
    steps when the step runs.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=STEP_ID_PATTERN, description="Identifier unique within the plan.")
    kind: StepKind
    purpose: str = Field(min_length=1, max_length=300, description="Why this step exists.")
    server: str | None = Field(default=None, description="MCP server, for tool steps.")
    tool: str | None = Field(default=None, description="Tool name, for tool steps.")
    arguments: dict[str, Any] = Field(default_factory=dict, description="Tool arguments.")
    for_each: str | None = Field(
        default=None,
        description="A binding to a list. The tool is called once per element, which the "
        "arguments reference as {{item: path}}.",
    )
    max_items: int | None = Field(
        default=None, ge=1, description="Upper bound on elements processed by for_each."
    )
    query: str | None = Field(default=None, description="Search text, for retrieval steps.")
    fallback_query: str | None = Field(
        default=None,
        description="Search text used when the bindings in query cannot be resolved, so "
        "that retrieval still runs when a tool step failed.",
    )
    filters: dict[str, Any] = Field(default_factory=dict, description="Retrieval filters.")
    top_k: int | None = Field(default=None, ge=1, le=20, description="Chunks to retrieve.")
    depends_on: list[str] = Field(
        default_factory=list, description="Steps that must complete before this one."
    )
    unavailable_reason: str | None = Field(
        default=None,
        description="Set during preparation when the step's tool cannot be used. The "
        "executor records such a step as failed without calling anything.",
    )


class Plan(BaseModel):
    """What the copilot intends to do for one request."""

    model_config = ConfigDict(extra="forbid")

    intent: str = Field(min_length=1, max_length=80, description="Short label of the request.")
    goal: str = Field(min_length=1, max_length=GOAL_MAX_LENGTH, description="The request restated.")
    planner: PlannerName = "rule-based"
    steps: list[PlanStep] = Field(default_factory=list)
    assumptions: list[str] = Field(
        default_factory=list,
        description="Choices the planner made where the request left something open.",
    )
    time_range: PlanTimeRange | None = None
