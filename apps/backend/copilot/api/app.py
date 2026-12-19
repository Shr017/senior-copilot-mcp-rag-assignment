"""Application factory of the copilot backend.

``create_app`` returns the FastAPI application. Its lifespan assembles the
services, opens the task group that runs execute in, and performs the first
tool discovery. A failed discovery does not stop the application: servers are
probed again before each run.
"""

import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import asynccontextmanager
from typing import Any

import anyio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from copilot import APP_NAME, APP_VERSION
from copilot.api.errors import install_error_handlers
from copilot.api.routes import router
from copilot.api.services import Services, build_services
from copilot.llm.factory import build_llm_provider
from copilot.registry.config import load_server_configs
from copilot.retrieval.rag_setup import build_rag_retriever
from copilot.settings import CopilotSettings
from opskit.logging import get_logger

logger = get_logger(__name__)

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type AsgiApp = Callable[[Scope, Receive, Send], Awaitable[None]]
type ServicesFactory = Callable[[CopilotSettings], Awaitable[Services]]

_MILLISECONDS = 1000.0


class RequestLogMiddleware:
    """Write one structured log line per HTTP request.

    Written as plain ASGI so that it never buffers a response body, which
    matters for the event stream of the chat route.
    """

    def __init__(self, app: AsgiApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on and log its outcome."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = time.perf_counter()
        status: list[int] = []

        async def capture(message: Message) -> None:
            if message["type"] == "http.response.start":
                status.append(int(message["status"]))
            await send(message)

        try:
            await self._app(scope, receive, capture)
        finally:
            logger.info(
                "http_request",
                method=scope["method"],
                path=scope["path"],
                status=status[0] if status else None,
                duration_ms=round((time.perf_counter() - started) * _MILLISECONDS, 2),
            )


async def assemble_services(settings: CopilotSettings) -> Services:
    """Build the production services: HTTP MCP clients, the RAG index, the model."""
    retriever = await anyio.to_thread.run_sync(build_rag_retriever, settings.rag_ingest_on_startup)
    return build_services(
        settings,
        servers=load_server_configs(settings.mcp_servers_config, os.environ),
        retriever=retriever,
        llm=build_llm_provider(settings),
    )


def create_app(
    settings: CopilotSettings, services_factory: ServicesFactory = assemble_services
) -> FastAPI:
    """Return the backend application.

    Args:
        settings: Backend configuration.
        services_factory: Builds the services at start-up. Tests pass a
            factory that assembles them over in-process servers.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = await services_factory(settings)
        app.state.services = services
        try:
            await services.registry.refresh()
            async with anyio.create_task_group() as run_tasks:
                app.state.run_tasks = run_tasks
                logger.info("backend_started", mode=services.mode)
                yield
                run_tasks.cancel_scope.cancel()
        finally:
            if services.llm is not None:
                await services.llm.aclose()
            services.store.close()

    app = FastAPI(
        title="Operations Copilot",
        version=APP_VERSION,
        description=f"{APP_NAME}: MCP orchestration and document RAG.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins(),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(RequestLogMiddleware)
    install_error_handlers(app)
    app.include_router(router)
    return app
