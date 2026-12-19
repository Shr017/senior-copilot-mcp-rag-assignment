"""Secret redaction for anything that may be logged or returned to a caller.

Redaction is applied by the log formatter to every record, so a secret that
reaches a log call by mistake is still masked. It works on two signals: the
name of a field (``authorization``, ``token``) and the shape of a value
(``Bearer ...``, well-known key prefixes).
"""

import re
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

MASK = "***redacted***"

# A field name is split into words ("x-api-key", "llmApiKey" and
# "LLM_API_KEY" all contain the words "api" and "key") and is sensitive when
# one of these words, or one of these pairs of adjacent words, occurs in it.
_SENSITIVE_WORDS = frozenset(
    {
        "authorization",
        "token",
        "secret",
        "password",
        "passwd",
        "apikey",
        "cookie",
        "credential",
        "credentials",
        "approval",
    }
)
_SENSITIVE_PAIRS = frozenset(
    {("api", "key"), ("signing", "key"), ("private", "key"), ("access", "key")}
)
# A name that ends in one of these words describes a secret rather than
# holding one: "approval_id" identifies an approval request and "token_count"
# counts tokens. Masking such fields would only make the logs less useful.
_DESCRIPTIVE_LAST_WORDS = frozenset(
    {"id", "ids", "count", "status", "state", "ttl", "seconds", "expires", "at", "required"}
)
_CAMEL_CASE_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_WORD = re.compile(r"[a-z0-9]+")

_SECRET_VALUE_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{4,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{8,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{8,}"),
)


def is_sensitive_key(key: str) -> bool:
    """Return True when a field name suggests that its value is a secret."""
    words = _WORD.findall(_CAMEL_CASE_BOUNDARY.sub("_", key).lower())
    if not words or words[-1] in _DESCRIPTIVE_LAST_WORDS:
        return False
    if any(word in _SENSITIVE_WORDS for word in words):
        return True
    return any(pair in _SENSITIVE_PAIRS for pair in pairwise(words))


def redact_text(text: str) -> str:
    """Mask secret-shaped substrings inside free text."""
    redacted = text
    for pattern in _SECRET_VALUE_PATTERNS:
        redacted = pattern.sub(MASK, redacted)
    return redacted


def redact(value: Any) -> Any:
    """Return a copy of ``value`` with secrets masked.

    Mappings and sequences are walked recursively. Values under a sensitive
    key are replaced whole; other strings are scanned for secret-shaped text.
    A flag or an absent value under a sensitive key is kept, since neither
    can be a secret. The input is never modified.
    """
    if isinstance(value, Mapping):
        return {str(key): _redact_field(str(key), item) for key, item in value.items()}
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        return [redact(item) for item in value]
    return value


def _redact_field(key: str, value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    return MASK if is_sensitive_key(key) else redact(value)
