"""Two small MCP servers with scriptable behaviour, for orchestration tests.

They are built with the same toolkit as the production servers, so discovery,
validation, error mapping and approval work exactly as they do there. What is
scripted is only the business behaviour: which calls fail, how often, and how
slowly.
"""

from typing import Any

import anyio
from mcp.server import Server
from pydantic import BaseModel, ConfigDict, Field

from copilot.retrieval.port import RetrievalOutcome, RetrievalRequest, RetrievedPassage
from opskit.approval import ApprovalSigner, InMemoryNonceStore
from opskit.errors import ErrorCode, ToolError
from opskit.mcpkit import ApprovalGate, McpToolServer, ToolCall, ToolSpec

SIGNING_KEY = "toy-servers-signing-key-000001"
PLANT = "plant"
RECORDS = "records"


class Strict(BaseModel):
    """Base for toy inputs: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid")


class FindInput(Strict):
    query: str = Field(min_length=1)


class Item(BaseModel):
    item_id: str
    tag: str
    kind: str
    score: float


class FindOutput(BaseModel):
    results: list[Item]


class ItemInput(Strict):
    item_id: str = Field(min_length=1)


class DetailOutput(BaseModel):
    item_id: str
    alarm_names: list[str]
    priority: float


class TagInput(Strict):
    tag: str = Field(min_length=1)


class HistoryOutput(BaseModel):
    tag: str
    entries: list[str]


class NoteInput(Strict):
    title: str = Field(min_length=3)
    body: str = Field(min_length=3)


class NoteOutput(BaseModel):
    note_id: str
    title: str


class Script:
    """What the toy tools should do; a test adjusts it before running a plan."""

    def __init__(self) -> None:
        self.items = [
            Item(item_id="A-1", tag="BFP-101", kind="pump", score=1.0),
            Item(item_id="A-2", tag="BFP-102", kind="pump", score=0.6),
            Item(item_id="A-3", tag="PGC-301", kind="compressor", score=0.4),
        ]
        self.priorities = {"A-1": 61.0, "A-2": 88.0, "A-3": 40.0}
        self.missing_items: set[str] = set()
        self.flaky_failures = 0
        self.history_available = True
        self.delay_seconds = 0.0
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.notes: list[str] = []
        self.running = 0
        self.peak_running = 0

    async def _enter(self, tool: str, arguments: BaseModel) -> None:
        self.calls.append((tool, arguments.model_dump()))
        self.running += 1
        self.peak_running = max(self.peak_running, self.running)
        if self.delay_seconds:
            await anyio.sleep(self.delay_seconds)
        self.running -= 1

    async def find(self, arguments: FindInput, _call: ToolCall) -> FindOutput:
        await self._enter("find", arguments)
        words = arguments.query.lower().split()
        matches = [
            item
            for item in self.items
            if all(word in f"{item.tag} {item.kind}".lower() for word in words)
        ]
        return FindOutput(results=matches)

    async def detail(self, arguments: ItemInput, _call: ToolCall) -> DetailOutput:
        await self._enter("detail", arguments)
        if arguments.item_id in self.missing_items:
            raise ToolError(ErrorCode.NOT_FOUND, f"Item {arguments.item_id} was not found.")
        return DetailOutput(
            item_id=arguments.item_id,
            alarm_names=["Low Suction Pressure", "High Vibration"],
            priority=self.priorities.get(arguments.item_id, 10.0),
        )

    async def flaky(self, arguments: ItemInput, call: ToolCall) -> DetailOutput:
        await self._enter("flaky", arguments)
        if self.flaky_failures > 0:
            self.flaky_failures -= 1
            raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "Source system is restarting.")
        call.upstream_status = 200
        return DetailOutput(item_id=arguments.item_id, alarm_names=[], priority=1.0)

    async def history(self, arguments: TagInput, _call: ToolCall) -> HistoryOutput:
        await self._enter("history", arguments)
        if not self.history_available:
            raise ToolError(ErrorCode.UPSTREAM_ERROR, "Records database is corrupt.")
        return HistoryOutput(tag=arguments.tag, entries=[f"{arguments.tag}: strainer cleaned"])

    async def write_note(self, arguments: NoteInput, _call: ToolCall) -> NoteOutput:
        await self._enter("write_note", arguments)
        self.notes.append(arguments.title)
        return NoteOutput(note_id=f"N-{len(self.notes)}", title=arguments.title)


def build_toy_servers(script: Script) -> dict[str, Server[Any]]:
    """Return the two toy servers by name."""

    def read(name: str, input_model: Any, output_model: Any, handler: Any) -> ToolSpec[Any, Any]:
        return ToolSpec(
            name=name,
            title=name.title(),
            description=f"Toy tool {name}.",
            input_model=input_model,
            output_model=output_model,
            handler=handler,
        )

    plant = McpToolServer(
        PLANT,
        "1.0.0",
        "Toy plant data.",
        [
            read("find", FindInput, FindOutput, script.find),
            read("detail", ItemInput, DetailOutput, script.detail),
            read("flaky", ItemInput, DetailOutput, script.flaky),
        ],
    )
    records = McpToolServer(
        RECORDS,
        "1.0.0",
        "Toy records.",
        [
            read("history", TagInput, HistoryOutput, script.history),
            ToolSpec(
                name="write_note",
                title="Write Note",
                description="Store a note.",
                input_model=NoteInput,
                output_model=NoteOutput,
                handler=script.write_note,
                read_only=False,
                requires_approval=True,
                idempotent=False,
            ),
        ],
        ApprovalGate(ApprovalSigner(SIGNING_KEY), InMemoryNonceStore()),
    )
    return {PLANT: plant.server, RECORDS: records.server}


def passage(doc_id: str, text: str, **overrides: Any) -> RetrievedPassage:
    """Build a retrieved passage with sensible defaults."""
    fields: dict[str, Any] = {
        "chunk_id": f"{doc_id}-c1",
        "doc_id": doc_id,
        "title": f"Document {doc_id}",
        "doc_type": "operating_procedure",
        "revision": "C",
        "status": "current",
        "section_path": ["4 Abnormal operation", "4.2 Low suction pressure"],
        "source_file": f"{doc_id.lower()}.md",
        "start_line": 40,
        "end_line": 58,
        "citation": f'{doc_id} rev C, section "4.2 Low suction pressure"',
        "text": text,
        "fused_score": 0.031,
        "dense_score": 0.71,
        "lexical_score": 6.2,
    }
    return RetrievedPassage(**{**fields, **overrides})


class ScriptedRetriever:
    """A retriever that returns prepared passages and records what it was asked."""

    def __init__(self, outcome: RetrievalOutcome | None = None) -> None:
        self.requests: list[RetrievalRequest] = []
        self.outcome = outcome
        self.failure: Exception | None = None

    async def search(self, request: RetrievalRequest) -> RetrievalOutcome:
        """Return the scripted outcome, or one default passage."""
        self.requests.append(request)
        if self.failure is not None:
            raise self.failure
        if self.outcome is not None:
            return self.outcome.model_copy(update={"query": request.query})
        return RetrievalOutcome(
            query=request.query,
            confidence="high",
            confidence_reason="scripted",
            passages=[passage("SOP-BFP-001", "Check the suction strainer differential pressure.")],
        )

    async def list_documents(self) -> list[dict[str, Any]]:
        """Return one fixed document summary."""
        return [{"doc_id": "SOP-BFP-001", "title": "Document SOP-BFP-001", "chunk_count": 1}]
