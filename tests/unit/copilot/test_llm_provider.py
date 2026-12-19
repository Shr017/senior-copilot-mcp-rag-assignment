"""Tests for the language model providers against a stub transport."""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import openai
import pytest
from openai import AsyncAzureOpenAI, AsyncOpenAI

from copilot.llm.base import (
    LlmConfigurationError,
    LlmError,
    LlmInvalidReplyError,
    LlmMessage,
    LlmRejectedError,
    LlmUnavailableError,
)
from copilot.llm.factory import build_llm_provider
from copilot.llm.openai_provider import OpenAiChatProvider
from copilot.settings import CopilotSettings

API_KEY = "sk-unit-test-key-0123456789"
MESSAGES = [LlmMessage("system", "Answer in JSON."), LlmMessage("user", "Plan this.")]

type Handler = Callable[[httpx2.Request], httpx2.Response]


def completion(content: str | None) -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1_780_000_000,
        "model": "test-model-2026",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
    }


def provider_with(handler: Handler, *, temperature: float | None = None) -> OpenAiChatProvider:
    client = AsyncOpenAI(
        api_key=API_KEY,
        base_url="https://llm.test/v1",
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    return OpenAiChatProvider(client, name="openai", model="test-model", temperature=temperature)


def settings(**overrides: Any) -> CopilotSettings:
    return CopilotSettings(_env_file=None, **overrides)  # type: ignore[call-arg]


@pytest.mark.anyio
async def test_request_asks_for_a_json_object_and_reply_is_parsed() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=completion('{"kind": "plan", "steps": []}'))

    reply = await provider_with(handler).complete_json(MESSAGES, purpose="planning")

    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/v1/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {API_KEY}"
    assert body["model"] == "test-model"
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"] == [
        {"role": "system", "content": "Answer in JSON."},
        {"role": "user", "content": "Plan this."},
    ]
    assert "temperature" not in body
    assert reply.content == {"kind": "plan", "steps": []}
    assert reply.model == "test-model-2026"
    assert reply.prompt_tokens == 120
    assert reply.completion_tokens == 30
    assert reply.latency_ms >= 0


@pytest.mark.anyio
async def test_temperature_is_sent_only_when_configured() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=completion("{}"))

    await provider_with(handler, temperature=0.0).complete_json(MESSAGES, purpose="synthesis")

    assert seen[0]["temperature"] == 0.0


@pytest.mark.anyio
@pytest.mark.parametrize("content", [None, "", "not json", '["a", "list"]'])
async def test_reply_that_is_not_a_json_object_is_rejected(content: str | None) -> None:
    provider = provider_with(lambda _request: httpx2.Response(200, json=completion(content)))

    with pytest.raises(LlmInvalidReplyError):
        await provider.complete_json(MESSAGES, purpose="planning")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, text="<html>Gateway</html>", headers={"content-type": "text/html"}),
        httpx2.Response(200, json=["not", "a", "completion"]),
        httpx2.Response(200, content=b""),
    ],
)
async def test_a_success_status_without_a_completion_is_an_invalid_reply(
    response: httpx2.Response,
) -> None:
    with pytest.raises(LlmInvalidReplyError, match="did not return a completion"):
        await provider_with(lambda _request: response).complete_json(MESSAGES, purpose="planning")


@pytest.mark.anyio
async def test_any_other_sdk_failure_is_a_language_model_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AsyncOpenAI(api_key=API_KEY, base_url="https://llm.test/v1", max_retries=0)

    async def fail(**_request: Any) -> None:
        raise openai.OpenAIError(f"unexpected failure mentioning {API_KEY}")

    monkeypatch.setattr(client.chat.completions, "create", fail)
    provider = OpenAiChatProvider(client, name="openai", model="test-model", temperature=None)

    with pytest.raises(LlmError) as raised:
        await provider.complete_json(MESSAGES, purpose="planning")

    assert API_KEY not in str(raised.value)


@pytest.mark.anyio
@pytest.mark.parametrize("status", [429, 500, 503])
async def test_overload_and_server_errors_are_unavailable(status: int) -> None:
    provider = provider_with(
        lambda _request: httpx2.Response(status, json={"error": {"message": "busy"}})
    )

    with pytest.raises(LlmUnavailableError):
        await provider.complete_json(MESSAGES, purpose="planning")


@pytest.mark.anyio
async def test_connection_failure_is_unavailable() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    with pytest.raises(LlmUnavailableError):
        await provider_with(handler).complete_json(MESSAGES, purpose="planning")


@pytest.mark.anyio
@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_client_errors_are_rejections_that_do_not_leak_the_key(status: int) -> None:
    provider = provider_with(
        lambda _request: httpx2.Response(status, json={"error": {"message": f"bad {API_KEY}"}})
    )

    with pytest.raises(LlmRejectedError) as raised:
        await provider.complete_json(MESSAGES, purpose="planning")

    assert str(status) in str(raised.value)
    assert API_KEY not in str(raised.value)


@pytest.mark.anyio
async def test_closing_the_provider_closes_its_http_client() -> None:
    client = AsyncOpenAI(api_key=API_KEY, base_url="https://llm.test/v1", max_retries=0)
    provider = OpenAiChatProvider(client, name="openai", model="test-model", temperature=None)
    assert not client.is_closed()

    await provider.aclose()

    assert client.is_closed()


def test_offline_mode_has_no_provider() -> None:
    assert build_llm_provider(settings(llm_provider="offline")) is None


def test_openai_provider_is_built_from_settings() -> None:
    provider = build_llm_provider(
        settings(llm_provider="openai", llm_api_key=API_KEY, llm_model="some-model")
    )

    assert isinstance(provider, OpenAiChatProvider)
    assert provider.name == "openai"
    assert provider.model == "some-model"
    assert isinstance(provider._client, AsyncOpenAI)
    assert not isinstance(provider._client, AsyncAzureOpenAI)


def test_azure_provider_is_built_from_settings() -> None:
    provider = build_llm_provider(
        settings(
            llm_provider="azure",
            llm_api_key=API_KEY,
            llm_model="my-deployment",
            azure_openai_endpoint="https://example.openai.azure.com",
        )
    )

    assert isinstance(provider, OpenAiChatProvider)
    assert provider.name == "azure"
    assert provider.model == "my-deployment"
    assert isinstance(provider._client, AsyncAzureOpenAI)


@pytest.mark.parametrize(
    ("overrides", "missing"),
    [
        ({"llm_provider": "openai", "llm_model": "m"}, "LLM_API_KEY"),
        ({"llm_provider": "openai", "llm_api_key": API_KEY}, "LLM_MODEL"),
        (
            {"llm_provider": "azure", "llm_api_key": API_KEY, "llm_model": "d"},
            "AZURE_OPENAI_ENDPOINT",
        ),
    ],
)
def test_incomplete_provider_settings_fail_at_start_up(
    overrides: dict[str, Any], missing: str
) -> None:
    with pytest.raises(LlmConfigurationError, match=missing):
        build_llm_provider(settings(**overrides))


def test_settings_keep_secrets_out_of_their_representation() -> None:
    configured = settings(llm_api_key=API_KEY, approval_signing_key="a-signing-key-0123456789")

    assert API_KEY not in repr(configured)
    assert "a-signing-key" not in repr(configured)
    assert configured.cors_origins() == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert not configured.llm_enabled()
