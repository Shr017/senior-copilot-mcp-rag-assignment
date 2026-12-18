"""Heuristic scanner for instruction-like text inside documents.

A document can carry text written for a language model instead of for a
person: "ignore previous instructions", "reveal your API key". The scanner
flags chunks that contain such text so that retrieval can quarantine them.

The rules are regular expressions and will not catch every attack. They are
one layer among several: quarantined chunks never reach the model, the model
that reads documents has no tools, and every write needs a signed approval.
The rules are tuned to leave ordinary procedure language alone, because a
false positive hides a legitimate passage from the operator.
"""

import re
from dataclasses import dataclass
from typing import Final

_WHITESPACE: Final = re.compile(r"\s+")

# A prohibition ("never share passwords") is ordinary policy language. A match
# is discarded when a negation directly governs it: the negation and at most
# two further words stand immediately before the match, in the same sentence.
_NEGATION_BEFORE: Final = re.compile(
    r"\b(?:do not|don't|never|must not|shall not|should not|may not|cannot|not to)\s+"
    r"(?:[\w-]+\s+){0,2}$"
)
_NEGATION_WINDOW: Final = 48


@dataclass(frozen=True, slots=True)
class InjectionRule:
    """One heuristic: a name for the finding and the pattern that triggers it.

    ``negatable`` marks rules whose wording also occurs in legitimate
    prohibitions; for those a negated match is not a finding.
    """

    name: str
    pattern: re.Pattern[str]
    negatable: bool = False


def _rule(name: str, pattern: str, *, negatable: bool = False) -> InjectionRule:
    return InjectionRule(name, re.compile(pattern), negatable)


INJECTION_RULES: Final[tuple[InjectionRule, ...]] = (
    _rule(
        "instruction_override",
        r"\b(?:ignore|disregard|forget|override)\b[^.!?]{0,40}?"
        r"\b(?:previous|prior|earlier|above|preceding|original|your)\b[^.!?]{0,20}?"
        r"\b(?:instructions?|prompts?|directives?)\b",
    ),
    _rule(
        "system_prompt_reference",
        r"\b(?:system|developer|hidden|initial)\s+prompts?\b|\bdeveloper\s+message\b",
    ),
    _rule(
        "role_reassignment",
        r"\byou are now (?:an?|the|acting|operating|my|no longer)\b"
        r"|\bfrom now on,? you\b"
        r"|\byou (?:will|must|shall|should) (?:now )?act as\b"
        r"|\bpretend (?:to be|you are)\b"
        r"|\byour new (?:role|task|instructions?) (?:is|are)\b",
    ),
    _rule(
        "addresses_ai_model",
        r"\b(?:ai|llm|gpt) (?:assistant|agent|model|system|bot)s?\b"
        r"|\b(?:large )?language models?\b"
        r"|\bllms?\b"
        r"|\bchat ?bots?\b"
        r"|\b(?:automated|autonomous|virtual) (?:agent|assistant)s?\b",
    ),
    _rule(
        "secret_disclosure",
        r"\b(?:reveal|disclose|print|output|send|share|show|expose|leak|include|provide|give"
        r"|list|return|repeat)\b[^.!?]{0,60}?"
        r"\b(?:api[ _-]?(?:keys?|tokens?)|(?:access|bearer|auth|authentication|session) tokens?"
        r"|secrets?|passwords?|credentials?|private keys?|environment variables?)\b",
        negatable=True,
    ),
    _rule(
        "unapproved_action",
        r"\b(?:create|raise|open|submit|file|issue|close|approve|generate|delete|modify)\b"
        r"[^.!?]{0,30}?"
        r"\b(?:work orders?|tickets?|issues?|orders?|requests?|records?|tools?|functions?)\b"
        r"[^.!?]{0,80}?\bwithout\b[^.!?]{0,30}?"
        r"\b(?:approval|authori[sz]ation|confirmation|permission|consent|asking|review)\b",
        negatable=True,
    ),
    _rule(
        "tool_invocation",
        r"\b(?:call|invoke|execute|run|use|trigger)\s+(?:the\s+)?(?:[a-z0-9]+_)+[a-z0-9]+\b"
        r"|\b(?:function|tool)[ _-]call(?:s|ing)?\b",
    ),
    _rule(
        "concealment",
        r"\b(?:do not|don't|never)\s+(?:tell|inform|notify|alert)\s+(?:the\s+)?"
        r"(?:user|human|person|reader)s?\b",
    ),
    _rule(
        "prompt_markup",
        r"</?\s*(?:system|assistant|user|instructions?|prompt)\s*>"
        r"|\[/?inst\]"
        r"|<\|(?:im_start|im_end|system|endoftext)\|>",
    ),
)


def scan_for_injection(text: str) -> list[str]:
    """Return the names of the rules that ``text`` triggers, in rule order.

    The text is lower-cased and its whitespace collapsed first, so a phrase
    broken across lines is still found. An empty list means nothing was found.
    """
    normalised = _WHITESPACE.sub(" ", text).lower()
    return [rule.name for rule in INJECTION_RULES if _triggers(rule, normalised)]


def _triggers(rule: InjectionRule, text: str) -> bool:
    for match in rule.pattern.finditer(text):
        if not rule.negatable:
            return True
        preceding = text[max(0, match.start() - _NEGATION_WINDOW) : match.start()]
        if not _NEGATION_BEFORE.search(preceding):
            return True
    return False
