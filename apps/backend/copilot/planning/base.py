"""The planner port and the three things a planner can decide.

Given a request, a planner returns one of:

* a ``Plan`` to execute,
* a ``Clarification`` when the request lacks something essential,
* a ``Recall`` when the request asks about the previous answer and can be
  served from the stored run without calling any tool.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

from copilot.domain.plan import Plan
from copilot.domain.record import ConversationContext
from copilot.domain.tools import ToolDescriptor

type RecallTarget = Literal["trace", "evidence"]


@dataclass(frozen=True, slots=True)
class PlanningContext:
    """What a planner is given.

    Attributes:
        message: The user's request.
        now: The reference time against which relative periods are resolved.
        now_source: Where ``now`` came from, for the plan's assumptions.
        conversation: Memory and the previous run of this conversation.
        catalog: The tools that are currently available.
    """

    message: str
    now: datetime
    now_source: str
    conversation: ConversationContext
    catalog: list[ToolDescriptor] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Clarification:
    """A question back to the user, with examples of what would work."""

    question: str
    suggestions: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Recall:
    """A request about the previous answer: its execution trace or its evidence."""

    target: RecallTarget


type PlanningOutcome = Plan | Clarification | Recall


class PlanningFailedError(Exception):
    """A planner could not produce a usable outcome."""


class Planner(Protocol):
    """Decides what to do for a request."""

    async def plan(self, context: PlanningContext) -> PlanningOutcome:
        """Return a validated plan, a clarification, or a recall.

        Raises:
            PlanningFailedError: If no usable outcome could be produced.
        """
        ...
