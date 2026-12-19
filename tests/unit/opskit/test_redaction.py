"""Tests for secret redaction."""

import pytest

from opskit.redaction import MASK, is_sensitive_key, redact, redact_text


def test_sensitive_keys_are_recognised_case_insensitively() -> None:
    assert is_sensitive_key("Authorization")
    assert is_sensitive_key("ALARM_API_TOKEN")
    assert is_sensitive_key("llm_api_key")
    assert not is_sensitive_key("asset_id")


@pytest.mark.parametrize(
    "key",
    [
        "token",
        "github_token",
        "GITHUB-TOKEN",
        "accessToken",
        "x-api-key",
        "llmApiKey",
        "APPROVAL_SIGNING_KEY",
        "client_secret",
        "db_password",
        "set-cookie",
        "approval",
    ],
)
def test_names_that_hold_a_secret_are_sensitive(key: str) -> None:
    assert is_sensitive_key(key)


@pytest.mark.parametrize(
    "key",
    [
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "token_count",
        "approval_id",
        "approval_status",
        "expires_at",
        "group_key",
        "keyword",
        "",
    ],
)
def test_names_that_only_describe_a_secret_are_not_sensitive(key: str) -> None:
    assert not is_sensitive_key(key)


def test_token_usage_and_approval_identifiers_stay_readable_in_a_log_entry() -> None:
    entry = {
        "event": "llm_call",
        "prompt_tokens": 1234,
        "completion_tokens": 56,
        "approval_id": "apr-0123456789abcdef",
        "approval": "eyJ0b29sIjoi.c2lnbmF0dXJl",
    }

    assert redact(entry) == {**entry, "approval": MASK}


def test_flags_and_absent_values_under_a_sensitive_name_are_kept() -> None:
    entry = {"token": None, "password": False, "requires_approval": True, "secret": 0}

    assert redact(entry) == {**entry, "secret": MASK}


def test_values_under_sensitive_keys_are_masked() -> None:
    assert redact({"authorization": "Bearer abc123", "asset_id": "AST-1001"}) == {
        "authorization": MASK,
        "asset_id": "AST-1001",
    }


def test_nested_structures_are_walked() -> None:
    payload = {"headers": [{"x-api-key": "k"}, {"trace_id": "t-1"}], "count": 3}

    assert redact(payload) == {"headers": [{"x-api-key": MASK}, {"trace_id": "t-1"}], "count": 3}


def test_bearer_tokens_inside_text_are_masked() -> None:
    assert redact_text("sent Authorization: Bearer demo-token to api") == (
        f"sent Authorization: {MASK} to api"
    )


def test_known_key_prefixes_inside_text_are_masked() -> None:
    assert "sk-" not in redact_text("key sk-abcdefghijklmnop leaked")
    assert "ghp_" not in redact_text("token ghp_abcdefghijklmnop leaked")


def test_ordinary_text_is_left_alone() -> None:
    text = "Low Suction Pressure on BFP-101 at 3.0 bar"

    assert redact_text(text) == text


def test_input_is_not_modified() -> None:
    payload = {"token": "secret"}

    redact(payload)

    assert payload == {"token": "secret"}


def test_non_string_scalars_pass_through() -> None:
    assert redact(42) == 42
    assert redact(None) is None
    assert redact(b"raw") == b"raw"
