"""Composition of an issue from structured facts.

The server, not the caller, lays out the issue. That keeps every issue in the
same shape and lets two small protections be applied in one place: labels are
normalised, and ``@name`` mentions are defused so that text taken from alarms
or documents cannot notify people on the tracker.
"""

import re
from collections.abc import Sequence

from issues_mcp.models import DraftIssueInput

BASE_LABEL = "alarm-management"
FOOTER = (
    "_Drafted by the Operations Copilot from alarm, maintenance and procedure evidence. "
    "Review before acting._"
)
_MENTION = re.compile(r"(?<![\w`])@([A-Za-z0-9][A-Za-z0-9-]*)")
_LABEL_DISALLOWED = re.compile(r"[^a-z0-9:._ -]")
_WHITESPACE = re.compile(r"\s+")
_MAX_QUERY_WORDS = 6
_MIN_QUERY_WORD_LENGTH = 4


def defuse_mentions(text: str) -> str:
    """Wrap ``@name`` in backticks so the tracker does not notify anyone."""
    return _MENTION.sub(r"`@\1`", text)


def normalise_labels(labels: Sequence[str], severity: str | None) -> list[str]:
    """Return lower-case, deduplicated labels, always including the base label."""
    candidates = [BASE_LABEL, *labels]
    if severity is not None:
        candidates.append(f"severity:{severity}")
    normalised: list[str] = []
    for label in candidates:
        cleaned = _WHITESPACE.sub(" ", _LABEL_DISALLOWED.sub("", label.lower())).strip()
        if cleaned and cleaned not in normalised:
            normalised.append(cleaned)
    return normalised


def compose_body(draft: DraftIssueInput) -> str:
    """Lay out the issue body in Markdown."""
    sections: list[str] = ["## Summary", defuse_mentions(draft.summary)]
    asset_lines = [
        f"- **{label}:** {defuse_mentions(value)}"
        for label, value in (
            ("Asset", draft.asset_name),
            ("Tag", draft.asset_tag),
            ("Severity", draft.severity),
        )
        if value
    ]
    if asset_lines:
        sections += ["## Asset", "\n".join(asset_lines)]
    if draft.observations:
        sections += ["## Observations", _bullets(draft.observations)]
    if draft.recommended_actions:
        sections += ["## Recommended actions", _numbered(draft.recommended_actions)]
    if draft.references:
        sections += ["## References", _bullets(draft.references)]
    sections += ["---", FOOTER]
    return "\n\n".join(sections)


def duplicate_query(draft: DraftIssueInput) -> str:
    """Return the search text used to look for an existing issue on the same subject.

    The asset tag is the most selective term when it is known. Otherwise the
    longer words of the title are used.
    """
    if draft.asset_tag:
        return draft.asset_tag
    words = [
        word
        for word in re.findall(r"[A-Za-z0-9-]+", draft.title)
        if len(word) >= _MIN_QUERY_WORD_LENGTH
    ]
    return " ".join(words[:_MAX_QUERY_WORDS]) or draft.title


def _bullets(lines: Sequence[str]) -> str:
    return "\n".join(f"- {defuse_mentions(line)}" for line in lines)


def _numbered(lines: Sequence[str]) -> str:
    return "\n".join(f"{index}. {defuse_mentions(line)}" for index, line in enumerate(lines, 1))
