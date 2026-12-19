"""A run outlives the HTTP request that started it.

The backend is served over a real socket, because only a real connection can
be dropped half way through a response. The client reads the first event of
the stream and hangs up. The run has to finish regardless, and be stored.
"""

import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest
from fastapi import FastAPI

from copilot.llm.base import LlmMessage, LlmReply, LlmUnavailableError
from copilot.retrieval.port import DocumentRetriever
from support.app import build_backend
from support.servers import serve_in_thread

pytestmark = pytest.mark.e2e

REQUEST = "Investigate recurring high-severity alarms for Boiler Feed Pump 101"
PLANNING_DELAY_SECONDS = 0.5
STORED_WITHIN_SECONDS = 30.0
POLL_INTERVAL_SECONDS = 0.1


class SlowUnavailableLlm:
    """A model that takes a while to fail, which keeps a run busy.

    Planning and synthesis both fall back to their deterministic paths, so
    the run still completes; it only takes long enough for a client to leave
    while it is under way.
    """

    name = "slow"
    model = "slow-model"

    async def complete_json(self, messages: Sequence[LlmMessage], *, purpose: str) -> LlmReply:
        """Wait, then fail as an unreachable provider would."""
        await anyio.sleep(PLANNING_DELAY_SECONDS)
        raise LlmUnavailableError("The language model could not be reached.")

    async def aclose(self) -> None:
        """Nothing to release."""


def first_event(response: httpx.Response) -> dict[str, Any]:
    """Read the stream up to the end of its first event and return the event's data."""
    for line in response.iter_lines():
        if line.startswith("data:"):
            return dict(json.loads(line.removeprefix("data:").strip()))
    raise AssertionError("the stream ended before its first event")


def wait_for_stored_run(client: httpx.Client, conversation_id: str) -> dict[str, Any]:
    """Poll until the conversation has a stored run and return it."""
    deadline = time.monotonic() + STORED_WITHIN_SECONDS
    while time.monotonic() < deadline:
        runs = client.get(f"/api/conversations/{conversation_id}").json()["runs"]
        if runs:
            return dict(runs[0])
        time.sleep(POLL_INTERVAL_SECONDS)
    raise AssertionError("the run was not stored after the client disconnected")


def test_a_run_finishes_and_is_stored_after_its_client_disconnects(
    simulator: FastAPI, corpus_retriever: DocumentRetriever, tmp_path: Path
) -> None:
    app = build_backend(
        simulator=simulator,
        retriever=corpus_retriever,
        issue_store=tmp_path / "issues.json",
        llm=SlowUnavailableLlm(),
    )
    with serve_in_thread(app) as base_url, httpx.Client(base_url=base_url, timeout=30) as client:
        with client.stream("POST", "/api/chat", json={"message": REQUEST}) as response:
            started = first_event(response)
        conversation_id = started["data"]["conversation_id"]
        # Leaving the block closed the connection with the run barely begun.
        assert client.get(f"/api/conversations/{conversation_id}").json()["runs"] == []

        stored = wait_for_stored_run(client, conversation_id)
        after = client.post("/api/chat", json={"message": "Which MCP server handled each step?"})

    assert started["type"] == "run_started"
    assert stored["run_id"] == started["run_id"]
    assert stored["status"] == "completed"
    assert stored["answer"]["summary"]["citations"]
    assert all(step["status"] == "completed" for step in stored["steps"])
    assert after.status_code == 200
