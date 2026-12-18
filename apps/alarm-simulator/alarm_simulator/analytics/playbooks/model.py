"""The shape of an operator response playbook.

A playbook is static engineering knowledge, written to agree with the site
operating procedures. Asset tags are not written into the text: placeholders
such as ``{standby}`` are filled from the asset catalogue when a playbook is
applied, so one playbook serves every asset with that alarm.
"""

from dataclasses import dataclass
from enum import StrEnum


class StepCategory(StrEnum):
    """The kind of action a recommendation step asks for."""

    IMMEDIATE = "immediate"
    DIAGNOSTIC = "diagnostic"
    CORRECTIVE = "corrective"
    ESCALATION = "escalation"


class Likelihood(StrEnum):
    """How likely a probable cause is, relative to the others listed."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True, slots=True)
class PlaybookStep:
    """One action for the operator and the reason for it."""

    category: StepCategory
    action: str
    rationale: str


@dataclass(frozen=True, slots=True)
class Cause:
    """A probable cause of the alarm."""

    cause: str
    likelihood: Likelihood


@dataclass(frozen=True, slots=True)
class FollowUpRule:
    """A second alarm that changes the response when it follows the first.

    When ``alarm_name`` starts on the same asset within ``within_minutes`` of
    the alarm being handled, ``action_when_seen`` becomes the first step.
    Otherwise ``action_to_watch`` is appended so the operator knows what to
    look out for.
    """

    alarm_name: str
    within_minutes: int
    action_when_seen: str
    action_to_watch: str
    rationale: str


@dataclass(frozen=True, slots=True)
class Playbook:
    """The response to one alarm: ordered steps, causes and a follow-up rule."""

    steps: tuple[PlaybookStep, ...]
    causes: tuple[Cause, ...]
    follow_up: FollowUpRule | None = None
