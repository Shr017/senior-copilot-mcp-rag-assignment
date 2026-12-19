"""The HTTP routes of the copilot backend.

Handlers are thin: they validate the request, call one component, and return
its result. The chat route starts a run in the background and streams the
run's events to the client as server-sent events.
"""

import math
from collections.abc import AsyncIterator
from typing import Annotated, Any

import anyio
from anyio.abc import TaskGroup
from fastapi import APIRouter, Depends, Path, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from copilot import APP_NAME, APP_VERSION
from copilot.api.errors import ApiError
from copilot.api.services import Services
from copilot.approvals.service import ApprovalNotFoundError, ApprovalStateError
from copilot.domain.approval import ApprovalDecision
from copilot.domain.events import RunEvent
from copilot.orchestrator import new_conversation_id
from copilot.planning.rule_planner import EXAMPLE_REQUESTS
from opskit.logging import get_logger
from opskit.tracing import TraceContext, bind_trace, new_request_id, new_trace_id

logger = get_logger(__name__)

router = APIRouter()

IDENTIFIER_PATTERN = r"^[A-Za-z0-9_-]{1,80}$"
MAX_MESSAGE_LENGTH = 4000
_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    # Tells nginx not to buffer the stream, so events reach the browser as they occur.
    "X-Accel-Buffering": "no",
}

type Identifier = Annotated[str, Path(pattern=IDENTIFIER_PATTERN)]


class ChatRequest(BaseModel):
    """A user message, optionally continuing an existing conversation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    conversation_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)


class DecisionRequest(BaseModel):
    """The user's decision on a pending write."""

    model_config = ConfigDict(extra="forbid")

    decision: ApprovalDecision


def get_services(request: Request) -> Services:
    """Return the components assembled at start-up."""
    services: Services = request.app.state.services
    return services


def get_run_tasks(request: Request) -> TaskGroup:
    """Return the task group in which runs execute."""
    tasks: TaskGroup = request.app.state.run_tasks
    return tasks


type ServicesDependency = Annotated[Services, Depends(get_services)]


def format_sse(event: RunEvent) -> str:
    """Encode one run event as a server-sent event."""
    return f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"


@router.get("/health")
async def health(services: ServicesDependency) -> dict[str, Any]:
    """Report liveness and the last known state of each MCP server."""
    return {
        "status": "ok",
        "service": APP_NAME,
        "version": APP_VERSION,
        "mode": services.mode,
        "mcp_servers": {server.name: server.status for server in services.registry.servers()},
    }


@router.get("/api/config")
async def config(services: ServicesDependency) -> dict[str, Any]:
    """Return the runtime settings a client may know. No secret is included."""
    llm = services.llm
    return {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "mode": services.mode,
        "llm": {
            "provider": llm.name if llm is not None else "offline",
            "model": llm.model if llm is not None else None,
        },
        "example_requests": EXAMPLE_REQUESTS,
    }


@router.post("/api/chat")
async def chat(
    body: ChatRequest,
    services: ServicesDependency,
    run_tasks: Annotated[TaskGroup, Depends(get_run_tasks)],
) -> StreamingResponse:
    """Start a run for the message and stream its events.

    The run executes in the application's task group, not in the request. A
    client that disconnects stops receiving events, but the run still
    finishes and is stored.
    """
    conversation_id = body.conversation_id or new_conversation_id()
    send, receive = anyio.create_memory_object_stream[RunEvent](math.inf)

    async def publish(event: RunEvent) -> None:
        try:
            await send.send(event)
        except (anyio.BrokenResourceError, anyio.ClosedResourceError):
            logger.info("event_stream_closed_by_client", run_id=event.run_id)

    async def run() -> None:
        async with send:
            try:
                await services.orchestrator.run_turn(body.message, conversation_id, publish)
            except Exception:
                # The task group belongs to the application. An exception that
                # escaped here would cancel every other run and shut the
                # group down, so it ends with this run.
                logger.exception("run_task_crashed", conversation_id=conversation_id)

    async def stream() -> AsyncIterator[str]:
        async with receive:
            async for event in receive:
                yield format_sse(event)

    run_tasks.start_soon(run)
    return StreamingResponse(stream(), media_type="text/event-stream", headers=_SSE_HEADERS)


@router.get("/api/mcp/servers")
async def list_servers(services: ServicesDependency) -> dict[str, Any]:
    """Return the MCP servers and their tools as of the last discovery."""
    return {"servers": [server.model_dump(mode="json") for server in services.registry.servers()]}


@router.post("/api/mcp/refresh")
async def refresh_servers(services: ServicesDependency) -> dict[str, Any]:
    """Run tool discovery again and return the result."""
    servers = await services.registry.refresh()
    return {"servers": [server.model_dump(mode="json") for server in servers]}


@router.get("/api/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: Identifier, services: ServicesDependency
) -> dict[str, Any]:
    """Return every stored run of a conversation, oldest first.

    The approvals its runs asked for are included, so a client that loads a
    conversation again can still show, and decide, a write that is waiting.
    """
    runs = await services.store.list_runs(conversation_id)
    approvals = [
        approval.model_dump(mode="json")
        for run in runs
        for approval in await services.approvals.list_for_run(run.run_id)
    ]
    return {
        "conversation_id": conversation_id,
        "runs": [run.model_dump(mode="json") for run in runs],
        "approvals": approvals,
    }


@router.get("/api/runs/{run_id}")
async def get_run(run_id: Identifier, services: ServicesDependency) -> dict[str, Any]:
    """Return the stored record of one run: plan, trace, evidence and answer."""
    run = await services.store.get_run(run_id)
    if run is None:
        raise ApiError(404, f"Run {run_id} does not exist.")
    return run.model_dump(mode="json")


@router.get("/api/runs/{run_id}/approvals")
async def list_run_approvals(run_id: Identifier, services: ServicesDependency) -> dict[str, Any]:
    """Return the approvals one run asked for, as they stand now."""
    if await services.store.get_run(run_id) is None:
        raise ApiError(404, f"Run {run_id} does not exist.")
    approvals = await services.approvals.list_for_run(run_id)
    return {"run_id": run_id, "approvals": [item.model_dump(mode="json") for item in approvals]}


@router.post("/api/approvals/{approval_id}")
async def decide_approval(
    approval_id: Identifier, body: DecisionRequest, services: ServicesDependency
) -> dict[str, Any]:
    """Approve or reject a pending write. Approval executes the write."""
    trace = TraceContext(
        trace_id=new_trace_id(), request_id=new_request_id(), metadata_tag=approval_id
    )
    try:
        with bind_trace(trace):
            outcome = await services.approvals.decide(approval_id, body.decision, trace)
    except ApprovalNotFoundError as error:
        raise ApiError(404, "The approval request does not exist.") from error
    except ApprovalStateError as error:
        raise ApiError(
            409,
            f"The approval cannot be decided: {error}.",
            details={"approval_status": error.status},
        ) from error
    return {
        "approval": outcome.approval.model_dump(mode="json"),
        "step": outcome.step.model_dump(mode="json") if outcome.step is not None else None,
        "output": outcome.output,
        "error": outcome.error.model_dump() if outcome.error is not None else None,
        "gaps": outcome.gaps,
    }


@router.get("/api/rag/documents")
async def list_documents(services: ServicesDependency) -> dict[str, Any]:
    """Return the documents in the retrieval index."""
    return {"documents": await services.retriever.list_documents()}
