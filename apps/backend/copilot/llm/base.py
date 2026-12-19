"""The language model port.

The copilot needs exactly one capability from a language model: given a list
of messages, return a JSON object. Planning and synthesis are written against
this interface, so providers are interchangeable and a scripted stand-in can
replace the model in tests.

The application validates everything a model returns. It does not rely on a
provider's own structured-output features, which differ between providers.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

type Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class LlmMessage:
    """One message of a conversation with the model."""

    role: Role
    content: str


@dataclass(frozen=True, slots=True)
class LlmReply:
    """A model's reply, parsed as JSON, with usage figures for observability."""

    content: dict[str, Any]
    model: str
    latency_ms: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LlmError(Exception):
    """Base class for language model failures."""


class LlmConfigurationError(LlmError):
    """The provider is selected but its settings are incomplete."""


class LlmUnavailableError(LlmError):
    """The provider could not be reached, timed out, or is overloaded."""


class LlmRejectedError(LlmError):
    """The provider refused the request: bad credentials, bad request, or filtered content."""


class LlmInvalidReplyError(LlmError):
    """The model answered with something that is not a JSON object."""


class LlmProvider(Protocol):
    """A language model that answers with a JSON object."""

    @property
    def name(self) -> str:
        """Provider name, for logs and the configuration endpoint."""
        ...

    @property
    def model(self) -> str:
        """Model or deployment name."""
        ...

    async def complete_json(self, messages: Sequence[LlmMessage], *, purpose: str) -> LlmReply:
        """Send ``messages`` and return the model's JSON object.

        Args:
            messages: The conversation, system message first.
            purpose: What the call is for (``planning``, ``synthesis``); used
                only for logging.

        Raises:
            LlmError: If the call fails or the reply is not a JSON object.
        """
        ...

    async def aclose(self) -> None:
        """Release the provider's connections. Called once at shutdown."""
        ...
