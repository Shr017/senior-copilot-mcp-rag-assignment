"""Tests for the issue-tracker MCP server through a real MCP client."""

from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from connectors.issues.errors import IssueTrackerRateLimitError, IssueTrackerUnavailableError
from connectors.issues.github import GitHubIssueTracker
from connectors.issues.local import LocalIssueTracker
from connectors.issues.models import Issue, IssueStateFilter
from issues_mcp.drafting import compose_body, defuse_mentions, duplicate_query, normalise_labels
from issues_mcp.models import DraftIssueInput
from issues_mcp.server import build_server, build_tracker
from issues_mcp.settings import IssuesMcpSettings
from opskit.approval import ApprovalSigner

SIGNING_KEY = "issue-tracker-test-signing-key-1"
DRAFT = {
    "title": "Recurring high-severity alarms on Boiler Feed Pump 101",
    "summary": "Low Suction Pressure recurred 22 times in 90 days and is followed by vibration.",
    "asset_name": "Boiler Feed Pump 101",
    "asset_tag": "BFP-101",
    "severity": "high",
    "observations": ["Low Suction Pressure: 22 occurrences", "High Vibration: 9 occurrences"],
    "recommended_actions": ["Clean the suction strainer", "Check deaerator level control"],
    "references": ["SOP-BFP-001 rev C, section 4.2", "WO-2026-0298"],
    "labels": ["Reliability", "reliability", "Unit 1!"],
}


class FailingTracker:
    """A tracker whose every call fails, to exercise error paths."""

    name = "failing"

    def __init__(self, error: Exception) -> None:
        self._error = error

    async def search_issues(self, query: str, state: IssueStateFilter, limit: int) -> list[Issue]:
        raise self._error

    async def create_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        raise self._error

    async def aclose(self) -> None:
        return None


@pytest.fixture
def tracker(tmp_path: Path) -> LocalIssueTracker:
    return LocalIssueTracker(tmp_path / "issues.json")


@pytest.fixture
async def client(tracker: LocalIssueTracker) -> AsyncIterator[Client]:
    async with Client(build_server(tracker, SIGNING_KEY).server) as connected:
        yield connected


def error_of(result: Any) -> dict[str, Any]:
    assert result.is_error
    body: dict[str, Any] = result.structured_content["error"]
    return body


def approval_for(arguments: dict[str, Any]) -> str:
    return ApprovalSigner(SIGNING_KEY).issue("issue-tracker.create_issue", arguments)


# --- drafting helpers -------------------------------------------------------


def test_body_lays_out_every_section_in_order() -> None:
    body = compose_body(DraftIssueInput.model_validate(DRAFT))

    headings = [line for line in body.splitlines() if line.startswith("## ")]
    assert headings == [
        "## Summary",
        "## Asset",
        "## Observations",
        "## Recommended actions",
        "## References",
    ]
    assert "- **Tag:** BFP-101" in body
    assert "- Low Suction Pressure: 22 occurrences" in body
    assert "1. Clean the suction strainer\n2. Check deaerator level control" in body
    assert body.rstrip().endswith("Review before acting._")


def test_body_omits_empty_sections() -> None:
    minimal = DraftIssueInput(title="Chattering alarm", summary="A switch chatters all day.")

    body = compose_body(minimal)

    assert "## Asset" not in body
    assert "## Observations" not in body
    assert "## References" not in body


def test_mentions_are_defused_but_ordinary_text_is_not() -> None:
    assert defuse_mentions("ping @octocat and @plant-team now") == (
        "ping `@octocat` and `@plant-team` now"
    )
    assert defuse_mentions("mail ops@example.com at 3 bar @ 20 C") == (
        "mail ops@example.com at 3 bar @ 20 C"
    )
    assert defuse_mentions("already `@quoted`") == "already `@quoted`"


def test_labels_are_normalised_and_deduplicated() -> None:
    assert normalise_labels(["Reliability", "reliability", "Unit 1!", "  "], "high") == [
        "alarm-management",
        "reliability",
        "unit 1",
        "severity:high",
    ]


def test_duplicate_query_prefers_the_asset_tag() -> None:
    with_tag = DraftIssueInput.model_validate(DRAFT)
    without_tag = DraftIssueInput(
        title="Recurring high alarms on the feed pump", summary="Something keeps recurring."
    )

    assert duplicate_query(with_tag) == "BFP-101"
    assert duplicate_query(without_tag) == "Recurring high alarms feed pump"


# --- tools ------------------------------------------------------------------


@pytest.mark.anyio
async def test_server_registers_three_tools_and_one_write(client: Client) -> None:
    tools = (await client.list_tools()).tools

    assert [tool.name for tool in tools] == ["draft_issue", "search_issues", "create_issue"]
    assert [tool.name for tool in tools if tool.meta == {"requires_approval": True}] == [
        "create_issue"
    ]


@pytest.mark.anyio
async def test_draft_composes_the_issue_and_files_nothing(
    client: Client, tracker: LocalIssueTracker
) -> None:
    result = await client.call_tool("draft_issue", DRAFT)

    draft = result.structured_content
    assert draft["title"] == DRAFT["title"]
    assert draft["labels"] == ["alarm-management", "reliability", "unit 1", "severity:high"]
    assert draft["body"].startswith("## Summary")
    assert draft["possible_duplicates"] == []
    assert draft["warnings"] == []
    assert draft["tracker"] == "local"
    assert draft["stored"] is False
    assert await tracker.search_issues("", "all", 10) == []


@pytest.mark.anyio
async def test_draft_reports_possible_duplicates(
    client: Client, tracker: LocalIssueTracker
) -> None:
    await tracker.create_issue("Earlier issue", "Low suction pressure on BFP-101", [])

    result = await client.call_tool("draft_issue", DRAFT)

    draft = result.structured_content
    assert [issue["number"] for issue in draft["possible_duplicates"]] == [1]
    assert draft["warnings"] == [
        "1 open issue(s) look related. Check them before filing a new one."
    ]


@pytest.mark.anyio
async def test_draft_survives_a_failing_duplicate_check() -> None:
    failing = FailingTracker(IssueTrackerUnavailableError("GitHub could not be reached."))
    async with Client(build_server(failing, SIGNING_KEY).server) as client:
        result = await client.call_tool("draft_issue", DRAFT)

    draft = result.structured_content
    assert not result.is_error
    assert draft["body"].startswith("## Summary")
    assert draft["warnings"] == [
        "Existing issues could not be checked for duplicates: GitHub could not be reached."
    ]


@pytest.mark.anyio
async def test_draft_rejects_oversized_input(client: Client) -> None:
    result = await client.call_tool("draft_issue", {**DRAFT, "observations": ["x"] * 21})

    assert error_of(result)["code"] == "INVALID_ARGUMENT"


@pytest.mark.anyio
async def test_search_returns_matching_issues(client: Client, tracker: LocalIssueTracker) -> None:
    await tracker.create_issue("Recurring alarms on BFP-101", "Body", [])

    result = await client.call_tool("search_issues", {"query": "bfp-101"})

    assert result.structured_content["returned"] == 1
    assert result.structured_content["issues"][0]["title"] == "Recurring alarms on BFP-101"


@pytest.mark.anyio
async def test_search_failure_is_mapped_with_retry_information() -> None:
    error = IssueTrackerRateLimitError("GitHub is rate limiting requests.", status_code=429)
    error.attempts = 3
    async with Client(build_server(FailingTracker(error), SIGNING_KEY).server) as client:
        result = await client.call_tool("search_issues", {"query": "pump"})

    mapped = error_of(result)
    assert mapped["code"] == "RATE_LIMITED"
    assert mapped["retryable"] is True
    assert mapped["upstream_status"] == 429
    assert result.meta is not None
    assert result.meta["attempts"] == 3


@pytest.mark.anyio
async def test_create_without_approval_files_nothing(
    client: Client, tracker: LocalIssueTracker
) -> None:
    result = await client.call_tool(
        "create_issue", {"title": "Recurring alarms", "body": "Body of the issue"}
    )

    assert error_of(result)["code"] == "APPROVAL_REQUIRED"
    assert await tracker.search_issues("", "all", 10) == []


@pytest.mark.anyio
async def test_create_with_approval_files_the_drafted_issue(
    client: Client, tracker: LocalIssueTracker
) -> None:
    draft = (await client.call_tool("draft_issue", DRAFT)).structured_content
    arguments = {"title": draft["title"], "body": draft["body"], "labels": draft["labels"]}

    result = await client.call_tool(
        "create_issue", {**arguments, "approval": approval_for(arguments)}
    )

    created = result.structured_content
    assert created["number"] == 1
    assert created["url"] == "local://issues/1"
    assert created["labels"] == draft["labels"]
    stored = await tracker.search_issues("", "all", 10)
    assert stored[0].body == draft["body"]


@pytest.mark.anyio
async def test_create_failure_is_mapped() -> None:
    failing = FailingTracker(IssueTrackerUnavailableError("GitHub is down.", status_code=503))
    arguments = {"title": "Recurring alarms", "body": "Body of the issue", "labels": []}
    async with Client(build_server(failing, SIGNING_KEY).server) as client:
        result = await client.call_tool(
            "create_issue", {**arguments, "approval": approval_for(arguments)}
        )

    assert error_of(result)["code"] == "UPSTREAM_UNAVAILABLE"


# --- configuration ----------------------------------------------------------


def test_local_store_is_used_without_github_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    monkeypatch.setenv("ISSUES_LOCAL_STORE_PATH", str(tmp_path / "issues.json"))

    settings = IssuesMcpSettings()

    assert not settings.uses_github()
    assert isinstance(build_tracker(settings), LocalIssueTracker)
    assert settings.port == 9002


def test_github_is_used_when_token_and_repository_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_configuredToken0123456789")
    monkeypatch.setenv("GITHUB_REPOSITORY", "acme/plant")

    settings = IssuesMcpSettings()

    assert settings.uses_github()
    assert isinstance(build_tracker(settings), GitHubIssueTracker)
    assert "ghp_configuredToken" not in repr(settings)


def test_server_refuses_to_start_without_a_signing_key(tracker: LocalIssueTracker) -> None:
    with pytest.raises(ValueError, match="at least 16 bytes"):
        build_server(tracker, "")
