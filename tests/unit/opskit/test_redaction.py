"""Tests for secret redaction."""

from opskit.redaction import MASK, is_sensitive_key, redact, redact_text


def test_sensitive_keys_are_recognised_case_insensitively() -> None:
    assert is_sensitive_key("Authorization")
    assert is_sensitive_key("ALARM_API_TOKEN")
    assert is_sensitive_key("llm_api_key")
    assert not is_sensitive_key("asset_id")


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
