"""Tests for signed write approvals."""

import base64
import json

import pytest

from opskit.approval import (
    NONCE_RETENTION_MARGIN_SECONDS,
    ApprovalError,
    ApprovalSigner,
    InMemoryNonceStore,
    canonical_arguments_hash,
)

KEY = "unit-test-signing-key-0123456789"
TOOL = "issue-tracker.create_issue"
ARGUMENTS = {"title": "Recurring Low Suction Pressure on BFP-101", "labels": ["alarm"]}


class FakeClock:
    """A clock the test moves by hand."""

    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def signer(clock: FakeClock) -> ApprovalSigner:
    return ApprovalSigner(KEY, clock)


@pytest.fixture
def nonces(clock: FakeClock) -> InMemoryNonceStore:
    return InMemoryNonceStore(clock)


def test_hash_ignores_key_order_and_the_approval_argument() -> None:
    first = canonical_arguments_hash({"a": 1, "b": [1, 2], "approval": "token"})
    second = canonical_arguments_hash({"b": [1, 2], "a": 1})

    assert first == second


def test_hash_changes_when_any_argument_changes() -> None:
    assert canonical_arguments_hash({"a": 1}) != canonical_arguments_hash({"a": 2})


def test_valid_token_verifies(signer: ApprovalSigner, nonces: InMemoryNonceStore) -> None:
    token = signer.issue(TOOL, ARGUMENTS)

    claims = signer.verify(token, TOOL, {**ARGUMENTS, "approval": token}, nonces)

    assert claims.tool == TOOL
    assert claims.arguments_hash == canonical_arguments_hash(ARGUMENTS)


def test_token_cannot_be_used_twice(signer: ApprovalSigner, nonces: InMemoryNonceStore) -> None:
    token = signer.issue(TOOL, ARGUMENTS)
    signer.verify(token, TOOL, ARGUMENTS, nonces)

    with pytest.raises(ApprovalError, match="already been used"):
        signer.verify(token, TOOL, ARGUMENTS, nonces)


def test_token_is_bound_to_the_arguments(
    signer: ApprovalSigner, nonces: InMemoryNonceStore
) -> None:
    token = signer.issue(TOOL, ARGUMENTS)

    with pytest.raises(ApprovalError, match="does not match these arguments"):
        signer.verify(token, TOOL, {**ARGUMENTS, "title": "Something else"}, nonces)


def test_token_is_bound_to_the_tool(signer: ApprovalSigner, nonces: InMemoryNonceStore) -> None:
    token = signer.issue(TOOL, ARGUMENTS)

    with pytest.raises(ApprovalError, match="different tool"):
        signer.verify(token, "maintenance-workorders.create_work_order", ARGUMENTS, nonces)


def test_expired_token_is_rejected(
    signer: ApprovalSigner, nonces: InMemoryNonceStore, clock: FakeClock
) -> None:
    token = signer.issue(TOOL, ARGUMENTS, ttl_seconds=60)
    clock.now += 61

    with pytest.raises(ApprovalError, match="expired"):
        signer.verify(token, TOOL, ARGUMENTS, nonces)


def test_token_signed_with_another_key_is_rejected(
    nonces: InMemoryNonceStore, clock: FakeClock
) -> None:
    forged = ApprovalSigner("a-completely-different-key-9876", clock).issue(TOOL, ARGUMENTS)

    with pytest.raises(ApprovalError, match="signature is invalid"):
        ApprovalSigner(KEY, clock).verify(forged, TOOL, ARGUMENTS, nonces)


def test_tampered_claims_are_rejected(signer: ApprovalSigner, nonces: InMemoryNonceStore) -> None:
    body, _, signature = signer.issue(TOOL, ARGUMENTS).partition(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    claims["exp"] += 10_000
    tampered = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()

    with pytest.raises(ApprovalError, match="signature is invalid"):
        signer.verify(f"{tampered}.{signature}", TOOL, ARGUMENTS, nonces)


@pytest.mark.parametrize(
    "token",
    ["", "no-separator", ".only-signature", "only-body.", "\u00e9.\u00e9", "body.sign\u00e9"],
)
def test_malformed_tokens_are_rejected(
    signer: ApprovalSigner, nonces: InMemoryNonceStore, token: str
) -> None:
    with pytest.raises(ApprovalError, match="malformed"):
        signer.verify(token, TOOL, ARGUMENTS, nonces)


def test_rejected_token_does_not_spend_its_nonce(
    signer: ApprovalSigner, nonces: InMemoryNonceStore
) -> None:
    token = signer.issue(TOOL, ARGUMENTS)
    with pytest.raises(ApprovalError):
        signer.verify(token, TOOL, {"title": "other"}, nonces)

    signer.verify(token, TOOL, ARGUMENTS, nonces)


def test_short_signing_key_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 16 bytes"):
        ApprovalSigner("short")


def test_nonce_store_forgets_nonces_only_well_after_their_token_expired(
    clock: FakeClock,
) -> None:
    store = InMemoryNonceStore(clock)
    expires_at = int(clock.now) + 10
    assert store.consume("n1", expires_at)
    assert not store.consume("n1", expires_at)

    clock.now = expires_at + NONCE_RETENTION_MARGIN_SECONDS - 1
    assert not store.consume("n1", expires_at)

    clock.now = expires_at + NONCE_RETENTION_MARGIN_SECONDS
    assert store.consume("n1", int(clock.now) + 10)


def test_a_token_cannot_be_replayed_at_the_moment_it_expires() -> None:
    """The signer and the nonce store read the clock at different instants."""
    signer_clock, store_clock = FakeClock(1_000_000.0), FakeClock(1_000_000.0)
    signer = ApprovalSigner(KEY, signer_clock)
    store = InMemoryNonceStore(store_clock)
    token = signer.issue(TOOL, ARGUMENTS, ttl_seconds=100)
    signer.verify(token, TOOL, ARGUMENTS, store)

    signer_clock.now = 1_000_099.999
    store_clock.now = 1_000_100.0

    with pytest.raises(ApprovalError, match="already been used"):
        signer.verify(token, TOOL, ARGUMENTS, store)
