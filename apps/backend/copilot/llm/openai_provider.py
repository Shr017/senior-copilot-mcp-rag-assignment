"""Language model provider for OpenAI, Azure OpenAI and compatible endpoints.

The OpenAI SDK exposes the same chat interface for its OpenAI and Azure
clients, so one provider class serves both; only the client passed in
differs. Prompt and reply text are never logged, only sizes and timing.
"""

import json
import time
from collections.abc import Sequence
from typing import Any

import openai
from openai import AsyncAzureOpenAI, AsyncOpenAI
from openai.types.chat import ChatCompletion

from copilot.llm.base import (
    LlmInvalidReplyError,
    LlmMessage,
    LlmRejectedError,
    LlmReply,
    LlmUnavailableError,
)
from opskit.logging import get_logger

logger = get_logger(__name__)

_MILLISECONDS = 1000.0


class OpenAiChatProvider:
    """Chat-completions provider returning JSON objects."""

    def __init__(
        self,
        client: AsyncOpenAI | AsyncAzureOpenAI,
        *,
        name: str,
        model: str,
        temperature: float | None = None,
    ) -> None:
        """Create the provider.

        Args:
            client: A configured OpenAI or Azure OpenAI client.
            name: Provider name reported in logs.
            model: Model name, or the deployment name on Azure.
            temperature: Sampling temperature. Omitted from the request when
                None, because some models accept only their default.
        """
        self._client = client
        self._name = name
        self._model = model
        self._temperature = temperature

    @property
    def name(self) -> str:
        """Provider name."""
        return self._name

    @property
    def model(self) -> str:
        """Model or deployment name."""
        return self._model

    async def complete_json(self, messages: Sequence[LlmMessage], *, purpose: str) -> LlmReply:
        """Send ``messages`` and return the model's JSON object."""
        request: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
            "response_format": {"type": "json_object"},
        }
        if self._temperature is not None:
            request["temperature"] = self._temperature

        started = time.perf_counter()
        try:
            completion = await self._client.chat.completions.create(**request)
        except (openai.APITimeoutError, openai.APIConnectionError) as error:
            raise LlmUnavailableError("The language model could not be reached.") from error
        except (openai.RateLimitError, openai.InternalServerError) as error:
            raise LlmUnavailableError("The language model is overloaded or failing.") from error
        except openai.APIStatusError as error:
            raise LlmRejectedError(
                f"The language model rejected the request (HTTP {error.status_code})."
            ) from error
        except openai.OpenAIError as error:
            # Whatever else the SDK raises, for example a response it cannot
            # parse, is a failure of the model call and is handled as one.
            raise LlmInvalidReplyError(
                f"The language model call failed ({type(error).__name__})."
            ) from error
        latency_ms = round((time.perf_counter() - started) * _MILLISECONDS, 2)
        if not isinstance(completion, ChatCompletion):
            # A proxy or gateway in front of the model can answer 200 with a
            # body of its own, which the SDK hands back unparsed.
            raise LlmInvalidReplyError("The language model endpoint did not return a completion.")

        text = completion.choices[0].message.content if completion.choices else None
        usage = completion.usage
        logger.info(
            "llm_call",
            purpose=purpose,
            provider=self._name,
            model=self._model,
            llm_latency_ms=latency_ms,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
        )
        return LlmReply(
            content=_parse_object(text),
            model=completion.model,
            latency_ms=latency_ms,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
        )

    async def aclose(self) -> None:
        """Close the HTTP connections of the SDK client."""
        await self._client.close()


def _parse_object(text: str | None) -> dict[str, Any]:
    if not text:
        raise LlmInvalidReplyError("The language model returned an empty reply.")
    try:
        parsed = json.loads(text)
    except ValueError as error:
        raise LlmInvalidReplyError("The language model reply is not valid JSON.") from error
    if not isinstance(parsed, dict):
        raise LlmInvalidReplyError("The language model reply is not a JSON object.")
    return parsed
