"""A language model stand-in that replays scripted replies."""

from collections.abc import Sequence
from typing import Any

from copilot.llm.base import LlmError, LlmMessage, LlmReply


class ScriptedLlm:
    """Returns prepared JSON objects in order and records every prompt.

    An exception in the script is raised instead of returned, which lets a
    test play out a provider failure at a chosen point.
    """

    name = "scripted"
    model = "scripted-model"

    def __init__(self, *replies: dict[str, Any] | LlmError) -> None:
        self._replies = list(replies)
        self.calls: list[tuple[str, list[LlmMessage]]] = []
        self.closed = False

    async def complete_json(self, messages: Sequence[LlmMessage], *, purpose: str) -> LlmReply:
        """Return the next scripted reply."""
        self.calls.append((purpose, list(messages)))
        if not self._replies:
            raise AssertionError("the scripted model was asked more often than it was scripted for")
        reply = self._replies.pop(0)
        if isinstance(reply, LlmError):
            raise reply
        return LlmReply(content=reply, model=self.model, latency_ms=1.0)

    async def aclose(self) -> None:
        """Record that the provider was closed."""
        self.closed = True

    def prompt(self, index: int = -1) -> str:
        """Return the user prompt of one recorded call."""
        return self.calls[index][1][-1].content
