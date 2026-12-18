"""Intent classification for the rule-based planner.

A request is matched against ordered rules; the first that applies names the
intent. The order encodes precedence: questions about the previous answer
come first, because they must not start a new investigation, and the most
general intent comes last.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class Intent(StrEnum):
    """What kind of request this is."""

    EXPLAIN_TRACE = "explain_trace"
    EXPLAIN_EVIDENCE = "explain_evidence"
    CONFIRM_WRITE = "confirm_write"
    KNOWLEDGE = "knowledge_lookup"
    KPI = "kpi_calculation"
    FLOOD = "flood_analysis"
    PRIORITIZE = "prioritize_and_escalate"
    RATIONALIZE = "rationalization_review"
    INVESTIGATE = "investigate_alarms"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Classification:
    """The intent of a request and the extras it asks for."""

    intent: Intent
    wants_issue: bool
    wants_work_order: bool


_RULES: tuple[tuple[Intent, re.Pattern[str]], ...] = (
    (
        Intent.EXPLAIN_TRACE,
        re.compile(
            r"which (mcp )?(server|tool)|handled each step"
            r"|(show|what).{0,40}(trace|steps (taken|run))"
            r"|how did you (get|find|do) (this|that)",
            re.IGNORECASE,
        ),
    ),
    (
        Intent.EXPLAIN_EVIDENCE,
        re.compile(
            r"how (did|does|do) the (document|evidence|procedure)|evidence influence"
            r"|why (did|do) you recommend|what (documents?|sources?) (did|were)"
            r"|where did (that|this|the recommendation) come from",
            re.IGNORECASE,
        ),
    ),
    (
        Intent.CONFIRM_WRITE,
        re.compile(
            r"^\s*(yes[,.]?\s*)?(please\s+)?(go ahead\b|(create|file|submit|raise|open)\s+"
            r"(it|that|this|the (github )?(issue|ticket|work order))\b)",
            re.IGNORECASE,
        ),
    ),
    (
        Intent.KNOWLEDGE,
        re.compile(
            r"^\s*(what|how|when|who|explain|describe|summari[sz]e)\b.{0,80}"
            r"\b(procedure|guideline|philosophy|standard|policy|instruction|manual|document"
            r"|bulletin|guide|article|limit)",
            re.IGNORECASE,
        ),
    ),
    (
        Intent.KPI,
        re.compile(
            r"\bkpi\b|efficiency|flood index|alarm density|nuisance (alarm )?score"
            r"|ack(nowledge?ment)? delay|response time",
            re.IGNORECASE,
        ),
    ),
    (Intent.FLOOD, re.compile(r"\bflood", re.IGNORECASE)),
    (
        Intent.PRIORITIZE,
        re.compile(
            r"highest[- ]priority|most urgent|prioriti[sz]e|escalat|attention first|top priority",
            re.IGNORECASE,
        ),
    ),
    (
        Intent.RATIONALIZE,
        re.compile(
            r"rationali[sz]|nuisance|chatter|\bstale\b|standing alarm|bad actor", re.IGNORECASE
        ),
    ),
    (
        Intent.INVESTIGATE,
        re.compile(
            r"investigat|recurring|root cause|contributing|diagnos|troubleshoot|what is wrong"
            r"|why (is|does|do|are)|alarms? (for|on|of)|maintenance history|\bissue\b|work order",
            re.IGNORECASE,
        ),
    ),
    (
        Intent.KNOWLEDGE,
        re.compile(
            r"procedure|guideline|philosophy|standard|policy|instruction|manual"
            r"|^\s*(what|how|when) (is|are|do|does|should)\b",
            re.IGNORECASE,
        ),
    ),
)
_ISSUE = re.compile(r"\b(github )?issues?\b|\bticket", re.IGNORECASE)
_WORK_ORDER = re.compile(r"\bwork[- ]orders?\b", re.IGNORECASE)


def classify(message: str) -> Classification:
    """Return the intent of ``message`` and the drafts it asks for."""
    intent = next(
        (candidate for candidate, pattern in _RULES if pattern.search(message)), Intent.UNKNOWN
    )
    return Classification(
        intent=intent,
        wants_issue=bool(_ISSUE.search(message)),
        wants_work_order=bool(_WORK_ORDER.search(message)),
    )
