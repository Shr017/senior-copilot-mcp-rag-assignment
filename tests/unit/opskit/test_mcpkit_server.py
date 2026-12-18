"""Tests for the MCP toolkit: discovery, validation, error mapping, approvals."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from mcp import Client, MCPError
from pydantic import BaseModel, ConfigDict, Field

from opskit.approval import ApprovalSigner, InMemoryNonceStore
from opskit.errors import ErrorCode, ToolError
from opskit.mcpkit import ApprovalGate, McpToolServer, ToolCall, ToolSpec
from opskit.tracing import current_trace

SIGNING_KEY = "unit-test-signing-key-0123456789"
SERVER_NAME = "test-server"


class EchoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, description="Text to echo.")
    repeat: int = Field(default=1, ge=1, le=3, description="How many times to repeat it.")


class EchoOutput(BaseModel):
    text: str
    trace_id: str


class NoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)


class NoteOutput(BaseModel):
    note_id: str
    title: str


async def echo(arguments: EchoInput, call: ToolCall) -> EchoOutput:
    call.upstream_status = 200
    call.attempts = 2
    bound = current_trace()
    assert bound is not None
    return EchoOutput(text=" ".join([arguments.text] * arguments.repeat), trace_id=bound.trace_id)


async def fail_upstream(_arguments: EchoInput, _call: ToolCall) -> EchoOutput:
    raise ToolError(
        ErrorCode.UPSTREAM_TIMEOUT,
        "The Alarm API did not answer in time.",
        upstream_status=504,
        attempts=3,
    )


async def crash(_arguments: EchoInput, _call: ToolCall) -> EchoOutput:
    raise RuntimeError("database password is hunter2")


async def return_wrong_type(_arguments: EchoInput, _call: ToolCall) -> EchoOutput:
    return {"text": "not a model"}  # type: ignore[return-value]


class NoteStore:
    """Counts writes so a test can prove a rejected call changed nothing."""

    def __init__(self) -> None:
        self.titles: list[str] = []

    async def create(self, arguments: NoteInput, _call: ToolCall) -> NoteOutput:
        self.titles.append(arguments.title)
        return NoteOutput(note_id=f"N-{len(self.titles)}", title=arguments.title)


def read_spec(name: str, handler: Any) -> ToolSpec[EchoInput, EchoOutput]:
    return ToolSpec(
        name=name,
        title=name.replace("_", " ").title(),
        description=f"Test tool {name}.",
        input_model=EchoInput,
        output_model=EchoOutput,
        handler=handler,
    )


@pytest.fixture
def signer() -> ApprovalSigner:
    return ApprovalSigner(SIGNING_KEY)


@pytest.fixture
def notes() -> NoteStore:
    return NoteStore()


@pytest.fixture
def tool_server(signer: ApprovalSigner, notes: NoteStore) -> McpToolServer:
    write_spec = ToolSpec(
        name="create_note",
        title="Create Note",
        description="Store a note.",
        input_model=NoteInput,
        output_model=NoteOutput,
        handler=notes.create,
        read_only=False,
        requires_approval=True,
        idempotent=False,
    )
    return McpToolServer(
        SERVER_NAME,
        "1.2.3",
        "Tools for tests.",
        [
            read_spec("echo", echo),
            read_spec("fail_upstream", fail_upstream),
            read_spec("crash", crash),
            read_spec("return_wrong_type", return_wrong_type),
            write_spec,
        ],
        ApprovalGate(signer, InMemoryNonceStore()),
    )


@pytest.fixture
async def client(tool_server: McpToolServer) -> AsyncIterator[Client]:
    async with Client(tool_server.server) as connected:
        yield connected


def error_of(result: Any) -> dict[str, Any]:
    assert result.is_error
    body: dict[str, Any] = result.structured_content["error"]
    return body


@pytest.mark.anyio
async def test_discovery_lists_every_tool_with_typed_schemas(client: Client) -> None:
    listing = await client.list_tools()

    tools = {tool.name: tool for tool in listing.tools}
    assert list(tools) == ["echo", "fail_upstream", "crash", "return_wrong_type", "create_note"]
    echo_tool = tools["echo"]
    assert echo_tool.description == "Test tool echo."
    assert echo_tool.input_schema["required"] == ["text"]
    assert echo_tool.input_schema["additionalProperties"] is False
    assert echo_tool.input_schema["properties"]["repeat"]["maximum"] == 3
    assert echo_tool.output_schema is not None
    assert set(echo_tool.output_schema["required"]) == {"text", "trace_id"}
    assert echo_tool.annotations is not None
    assert echo_tool.annotations.read_only_hint is True


@pytest.mark.anyio
async def test_write_tool_advertises_its_approval_requirement(client: Client) -> None:
    listing = await client.list_tools()

    create_note = next(tool for tool in listing.tools if tool.name == "create_note")
    assert "approval" in create_note.input_schema["properties"]
    assert "approval" in create_note.input_schema["required"]
    assert create_note.annotations is not None
    assert create_note.annotations.read_only_hint is False
    assert create_note.meta == {"requires_approval": True}


@pytest.mark.anyio
async def test_successful_call_returns_structured_content_and_metadata(client: Client) -> None:
    result = await client.call_tool(
        "echo", {"text": "hi", "repeat": 2}, meta={"trace_id": "trace-abc", "client_id": "tests"}
    )

    assert not result.is_error
    assert result.structured_content == {"text": "hi hi", "trace_id": "trace-abc"}
    assert result.meta is not None
    assert result.meta["trace_id"] == "trace-abc"
    assert result.meta["server"] == SERVER_NAME
    assert result.meta["tool"] == "echo"
    assert result.meta["outcome"] == "ok"
    assert result.meta["attempts"] == 2
    assert result.meta["upstream_status"] == 200
    assert result.meta["duration_ms"] >= 0


@pytest.mark.anyio
async def test_trace_identifier_is_generated_when_the_caller_sends_none(client: Client) -> None:
    result = await client.call_tool("echo", {"text": "hi"})

    assert result.meta is not None
    assert result.meta["trace_id"].startswith("trace-")
    assert result.structured_content["trace_id"] == result.meta["trace_id"]


@pytest.mark.anyio
async def test_invalid_arguments_are_rejected_before_the_handler_runs(client: Client) -> None:
    result = await client.call_tool("echo", {"text": "", "repeat": 9, "surprise": True})

    error = error_of(result)
    assert error["code"] == "INVALID_ARGUMENT"
    assert error["retryable"] is False
    assert {detail["field"] for detail in error["details"]} == {"text", "repeat", "surprise"}
    assert all("input" not in detail for detail in error["details"])


@pytest.mark.anyio
async def test_unknown_tool_is_a_protocol_error(client: Client) -> None:
    with pytest.raises(MCPError, match="Unknown tool: does_not_exist"):
        await client.call_tool("does_not_exist", {})


@pytest.mark.anyio
async def test_tool_error_is_mapped_to_an_error_result(client: Client) -> None:
    result = await client.call_tool("fail_upstream", {"text": "x"}, meta={"trace_id": "trace-9"})

    error = error_of(result)
    assert error == {
        "code": "UPSTREAM_TIMEOUT",
        "message": "The Alarm API did not answer in time.",
        "retryable": True,
        "upstream_status": 504,
        "details": None,
    }
    assert result.meta is not None
    assert result.meta["outcome"] == "error"
    assert result.meta["attempts"] == 3
    assert result.meta["upstream_status"] == 504
    assert result.meta["trace_id"] == "trace-9"


@pytest.mark.anyio
async def test_unexpected_exception_does_not_leak_its_message(client: Client) -> None:
    result = await client.call_tool("crash", {"text": "x"})

    error = error_of(result)
    assert error["code"] == "INTERNAL"
    assert "hunter2" not in str(result.structured_content)
    assert "hunter2" not in str(result.content)


@pytest.mark.anyio
async def test_output_that_breaks_the_schema_is_an_internal_error(client: Client) -> None:
    result = await client.call_tool("return_wrong_type", {"text": "x"})

    assert error_of(result)["code"] == "INTERNAL"


@pytest.mark.anyio
async def test_write_without_approval_is_refused(client: Client, notes: NoteStore) -> None:
    result = await client.call_tool("create_note", {"title": "Clean strainer"})

    assert error_of(result)["code"] == "APPROVAL_REQUIRED"
    assert notes.titles == []


@pytest.mark.anyio
async def test_write_with_valid_approval_runs_once(
    client: Client, notes: NoteStore, signer: ApprovalSigner
) -> None:
    arguments = {"title": "Clean strainer"}
    token = signer.issue(f"{SERVER_NAME}.create_note", arguments)

    first = await client.call_tool("create_note", {**arguments, "approval": token})
    second = await client.call_tool("create_note", {**arguments, "approval": token})

    assert first.structured_content == {"note_id": "N-1", "title": "Clean strainer"}
    assert error_of(second)["code"] == "APPROVAL_INVALID"
    assert "already been used" in error_of(second)["message"]
    assert notes.titles == ["Clean strainer"]


@pytest.mark.anyio
async def test_approval_for_other_arguments_is_refused(
    client: Client, notes: NoteStore, signer: ApprovalSigner
) -> None:
    token = signer.issue(f"{SERVER_NAME}.create_note", {"title": "Clean strainer"})

    result = await client.call_tool(
        "create_note", {"title": "Delete everything", "approval": token}
    )

    assert error_of(result)["code"] == "APPROVAL_INVALID"
    assert notes.titles == []


@pytest.mark.anyio
async def test_forged_approval_is_refused(client: Client, notes: NoteStore) -> None:
    arguments = {"title": "Clean strainer"}
    forged = ApprovalSigner("some-other-signing-key-000000").issue(
        f"{SERVER_NAME}.create_note", arguments
    )

    result = await client.call_tool("create_note", {**arguments, "approval": forged})

    assert error_of(result)["code"] == "APPROVAL_INVALID"
    assert notes.titles == []


@pytest.mark.anyio
async def test_invalid_arguments_do_not_spend_the_approval(
    client: Client, notes: NoteStore, signer: ApprovalSigner
) -> None:
    arguments = {"title": "Clean strainer"}
    token = signer.issue(f"{SERVER_NAME}.create_note", arguments)

    rejected = await client.call_tool("create_note", {"title": "", "approval": token})
    accepted = await client.call_tool("create_note", {**arguments, "approval": token})

    assert error_of(rejected)["code"] == "INVALID_ARGUMENT"
    assert not accepted.is_error


def test_duplicate_tool_names_are_refused() -> None:
    with pytest.raises(ValueError, match="duplicate tool name"):
        McpToolServer("s", "1", "", [read_spec("echo", echo), read_spec("echo", echo)])


def test_write_tool_without_a_gate_is_refused(notes: NoteStore) -> None:
    spec = ToolSpec(
        name="create_note",
        title="Create Note",
        description="Store a note.",
        input_model=NoteInput,
        output_model=NoteOutput,
        handler=notes.create,
        read_only=False,
        requires_approval=True,
    )

    with pytest.raises(ValueError, match="no gate is configured"):
        McpToolServer("s", "1", "", [spec])


def test_read_only_tool_cannot_require_approval() -> None:
    with pytest.raises(ValueError, match="read-only tool cannot require approval"):
        ToolSpec(
            name="echo",
            title="Echo",
            description="Echo.",
            input_model=EchoInput,
            output_model=EchoOutput,
            handler=echo,
            requires_approval=True,
        )
