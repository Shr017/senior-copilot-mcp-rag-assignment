"""Secret redaction for anything that may be logged or returned to a caller.

Redaction is applied by the log formatter to every record, so a secret that
reaches a log call by mistake is still masked. It works on two signals: the
name of a field (``authorization``, ``token``) and the shape of a value
(``Bearer ...``, well-known key prefixes).
"""

import re
from collections.abc import Mapping, Sequence
from typing import Any

MASK = "***redacted***"

_SENSITIVE_KEY_PARTS = (
    "authorization",
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "api-key",
    "signing_key",
    "cookie",
    "credential",
    "approval",
)

_SECRET_VALUE_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{4,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{8,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{8,}"),
)


def is_sensitive_key(key: str) -> bool:
    """Return True when a field name suggests that its value is a secret."""
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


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
    The input is never modified.
    """
    if isinstance(value, Mapping):
        return {
            str(key): MASK if is_sensitive_key(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        return [redact(item) for item in value]
    return value
