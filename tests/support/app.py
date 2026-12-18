"""Assemble the whole copilot inside the test process.

The application under test is the real backend. Its MCP clients connect to
the three real MCP servers, the alarm server calls the real Alarm API
simulator, and retrieval runs against the real document corpus. Only the
transports are in memory, and the embedder is the deterministic hashing one,
so the suite needs no network and no model download.
"""

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from alarm_simulator.app import create_app as create_simulator
from alarm_simulator.settings import Settings as SimulatorSettings
from copilot.api.app import create_app
from copilot.api.services import Services, build_services
from copilot.llm.base import LlmProvider
from copilot.registry.registry import ClientFactory
from copilot.retrieval.port import DocumentRetriever
from copilot.retrieval.rag_setup import build_rag_retriever
from copilot.settings import CopilotSettings
from rag.settings import EmbeddingProvider, RagSettings
from support.mcp import config_for, in_process_factory
from support.stack import (
    ALARM_API_TOKEN,
    ALARM_SERVER,
    ISSUES_SERVER,
    MAINTENANCE_SERVER,
    SIGNING_KEY,
    alarm_api_over,
    build_servers,
)

SERVER_NAMES = (ALARM_SERVER, MAINTENANCE_SERVER, ISSUES_SERVER)


def build_simulator() -> FastAPI:
    """Return the Alarm API simulator with its default dataset and faults enabled."""
    return create_simulator(SimulatorSettings(api_token=ALARM_API_TOKEN, enable_faults=True))


def build_corpus_retriever() -> DocumentRetriever:
    """Ingest the real corpus into an in-memory index and return the retriever."""
    settings = RagSettings(
        embedding_provider=EmbeddingProvider.HASHING, vector_store_path=":memory:"
    )
    return build_rag_retriever(True, settings)


def backend_settings(**overrides: Any) -> CopilotSettings:
    """Return backend settings that touch neither the environment nor the disk."""
    values: dict[str, Any] = {
        "copilot_db_path": ":memory:",
        "approval_signing_key": SIGNING_KEY,
        "mcp_retry_base_delay_seconds": 0.0,
        **overrides,
    }
    return CopilotSettings(_env_file=None, **values)  # type: ignore[call-arg]


def build_backend(
    *,
    simulator: FastAPI,
    retriever: DocumentRetriever,
    issue_store: Path,
    llm: LlmProvider | None = None,
    without_servers: tuple[str, ...] = (),
    wrap_factory: Callable[[ClientFactory], ClientFactory] | None = None,
) -> FastAPI:
    """Return the backend wired to in-process MCP servers.

    Args:
        simulator: The Alarm API the alarm server calls.
        retriever: The document retriever.
        issue_store: File used by the local issue tracker.
        llm: A language model stand-in, or None for offline mode.
        without_servers: Servers that behave as if they were down.
        wrap_factory: Wraps the MCP client factory, for example to count
            connections or to take a server down during a test.
    """

    async def assemble(settings: CopilotSettings) -> Services:
        servers = build_servers(issue_store, alarm_http_client=alarm_api_over(simulator))
        for name in without_servers:
            del servers[name]
        factory = in_process_factory(servers)
        return build_services(
            settings,
            servers=[config_for(name) for name in SERVER_NAMES],
            retriever=retriever,
            llm=llm,
            client_factory=wrap_factory(factory) if wrap_factory is not None else factory,
        )

    factory: Callable[[CopilotSettings], Awaitable[Services]] = assemble
    return create_app(backend_settings(), factory)


def parse_events(body: str) -> list[dict[str, Any]]:
    """Parse a server-sent event stream into the JSON payload of each event."""
    events: list[dict[str, Any]] = []
    for block in body.split("\n\n"):
        data = [line[len("data: ") :] for line in block.splitlines() if line.startswith("data: ")]
        if data:
            events.append(json.loads("\n".join(data)))
    return events
