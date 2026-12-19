"""Signed, single-use approvals for write operations.

A write tool must not run because a language model asked for it. It runs only
when a person has approved that exact call. The approval is a token that binds
together the tool, a hash of the arguments, an expiry time and a nonce, signed
with HMAC-SHA256.

The copilot's approval service holds the key and issues a token when the user
clicks approve. The MCP server holds the same key and verifies the token. The
language model never sees the key, so neither a generated plan nor text hidden
in a retrieved document can produce a valid approval.

Token layout: ``base64url(json claims) + "." + base64url(signature)``.
"""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

APPROVAL_ARGUMENT = "approval"
DEFAULT_TTL_SECONDS = 300
_MIN_KEY_BYTES = 16
_NONCE_BYTES = 16


class ApprovalError(Exception):
    """The approval token is missing, malformed, forged, expired or reused."""


@dataclass(frozen=True, slots=True)
class ApprovalClaims:
    """The statements carried by a verified approval token."""

    tool: str
    arguments_hash: str
    expires_at: int
    nonce: str


class NonceStore(Protocol):
    """Remembers which nonces have been spent."""

    def consume(self, nonce: str, expires_at: int) -> bool:
        """Mark ``nonce`` as spent; return False if it was spent before."""
        ...


NONCE_RETENTION_MARGIN_SECONDS = 60


class InMemoryNonceStore:
    """Nonce store for a single server process.

    Spent nonces are kept until their token has expired, plus a margin, which
    bounds memory without allowing a replay. The margin covers the moment at
    which a token expires: the signer and this store read the clock at
    slightly different times, and without it a nonce could be forgotten while
    its token was still being accepted.
    """

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._spent: dict[str, int] = {}
        self._lock = threading.Lock()

    def consume(self, nonce: str, expires_at: int) -> bool:
        """Mark ``nonce`` as spent; return False if it was spent before."""
        now = self._clock()
        with self._lock:
            self._spent = {
                key: expiry
                for key, expiry in self._spent.items()
                if expiry + NONCE_RETENTION_MARGIN_SECONDS > now
            }
            if nonce in self._spent:
                return False
            self._spent[nonce] = expires_at
            return True


def canonical_arguments_hash(arguments: Mapping[str, Any]) -> str:
    """Hash tool arguments in a form that is stable across processes.

    The ``approval`` argument itself is left out, because the token cannot
    contain its own hash. Keys are sorted and separators fixed so that the
    issuer and the verifier compute the same digest for equal arguments.
    """
    relevant = {key: value for key, value in arguments.items() if key != APPROVAL_ARGUMENT}
    canonical = json.dumps(relevant, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ApprovalSigner:
    """Issues and verifies approval tokens with a shared secret key."""

    def __init__(self, key: str, clock: Callable[[], float] = time.time) -> None:
        key_bytes = key.encode("utf-8")
        if len(key_bytes) < _MIN_KEY_BYTES:
            raise ValueError(f"approval signing key must be at least {_MIN_KEY_BYTES} bytes")
        self._key = key_bytes
        self._clock = clock

    def issue(
        self,
        tool: str,
        arguments: Mapping[str, Any],
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> str:
        """Return a token approving one call of ``tool`` with ``arguments``.

        Args:
            tool: The qualified tool name, ``server.tool``.
            arguments: The exact arguments that will be sent.
            ttl_seconds: How long the approval stays valid.
        """
        claims = {
            "tool": tool,
            "args": canonical_arguments_hash(arguments),
            "exp": int(self._clock()) + ttl_seconds,
            "nonce": secrets.token_hex(_NONCE_BYTES),
        }
        body = _encode(json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        return f"{body}.{_encode(self._sign(body))}"

    def verify(
        self,
        token: str,
        tool: str,
        arguments: Mapping[str, Any],
        nonce_store: NonceStore,
    ) -> ApprovalClaims:
        """Check a token against the call it is presented with.

        The checks run in an order that reveals nothing to a forger: the
        signature first, then expiry, then the binding to tool and arguments,
        and the nonce last so that a rejected token is not spent.

        Raises:
            ApprovalError: If any check fails.
        """
        body, separator, signature = token.partition(".")
        if not token.isascii() or not separator or not body or not signature:
            raise ApprovalError("approval token is malformed")
        if not hmac.compare_digest(_encode(self._sign(body)), signature):
            raise ApprovalError("approval token signature is invalid")
        claims = _parse_claims(body)
        if claims.expires_at <= self._clock():
            raise ApprovalError("approval token has expired")
        if claims.tool != tool:
            raise ApprovalError("approval token was issued for a different tool")
        if not hmac.compare_digest(claims.arguments_hash, canonical_arguments_hash(arguments)):
            raise ApprovalError("approval token does not match these arguments")
        if not nonce_store.consume(claims.nonce, claims.expires_at):
            raise ApprovalError("approval token has already been used")
        return claims

    def _sign(self, body: str) -> bytes:
        return hmac.new(self._key, body.encode("ascii"), hashlib.sha256).digest()


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _parse_claims(body: str) -> ApprovalClaims:
    try:
        raw = json.loads(_decode(body))
        return ApprovalClaims(
            tool=str(raw["tool"]),
            arguments_hash=str(raw["args"]),
            expires_at=int(raw["exp"]),
            nonce=str(raw["nonce"]),
        )
    except (binascii.Error, UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
        raise ApprovalError("approval token is malformed") from error
