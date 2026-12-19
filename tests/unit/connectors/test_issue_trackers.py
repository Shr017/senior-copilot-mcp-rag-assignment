"""Tests for the local and GitHub issue tracker back ends."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from connectors.issues.errors import (
    IssueTrackerAuthenticationError,
    IssueTrackerError,
    IssueTrackerNotFoundError,
    IssueTrackerRateLimitError,
    IssueTrackerUnavailableError,
    IssueTrackerValidationError,
)
from connectors.issues.github import GitHubIssueTracker
from connectors.issues.local import LocalIssueTracker
from opskit.retry import RetryPolicy

NOW = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
TOKEN = "ghp_unitTestToken0123456789"


async def no_sleep(_seconds: float) -> None:
    return None


# --- local store ------------------------------------------------------------


@pytest.fixture
def local(tmp_path: Path) -> LocalIssueTracker:
    return LocalIssueTracker(tmp_path / "store" / "issues.json", clock=lambda: NOW)


@pytest.mark.anyio
async def test_local_tracker_numbers_issues_and_persists_them(
    local: LocalIssueTracker, tmp_path: Path
) -> None:
    first = await local.create_issue("Recurring alarms on BFP-101", "Body one", ["alarm"])
    second = await local.create_issue("Chattering switch on RD-402", "Body two", [])

    assert (first.number, second.number) == (1, 2)
    assert first.url == "local://issues/1"
    assert first.state == "open"
    assert first.created_at == NOW
    assert first.tracker == "local"
    reopened = LocalIssueTracker(tmp_path / "store" / "issues.json")
    assert [issue.number for issue in await reopened.search_issues("", "all", 10)] == [2, 1]


@pytest.mark.anyio
async def test_local_search_needs_every_word_and_ignores_case(local: LocalIssueTracker) -> None:
    await local.create_issue("Recurring alarms on BFP-101", "Low suction pressure", [])
    await local.create_issue("Chattering switch on RD-402", "High level switch", [])

    assert [i.number for i in await local.search_issues("bfp-101 SUCTION", "open", 10)] == [1]
    assert await local.search_issues("bfp-101 switch", "open", 10) == []
    assert await local.search_issues("bfp-101", "closed", 10) == []
    assert len(await local.search_issues("on", "open", 1)) == 1


@pytest.mark.anyio
async def test_local_tracker_with_no_store_is_empty(local: LocalIssueTracker) -> None:
    assert await local.search_issues("anything", "all", 10) == []
    await local.aclose()


@pytest.mark.anyio
async def test_corrupt_local_store_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "issues.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(IssueTrackerUnavailableError, match="could not be read"):
        await LocalIssueTracker(path).search_issues("x", "all", 10)


@pytest.mark.anyio
async def test_unwritable_local_store_is_reported(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where a directory is needed", encoding="utf-8")

    with pytest.raises(IssueTrackerUnavailableError, match="could not be written"):
        await LocalIssueTracker(blocker / "issues.json").create_issue("Title here", "Body", [])


# --- GitHub -----------------------------------------------------------------


def github_item(number: int, **overrides: Any) -> dict[str, Any]:
    item = {
        "number": number,
        "title": f"Issue {number}",
        "body": "Details",
        "state": "open",
        "labels": [{"name": "alarm-management"}],
        "html_url": f"https://github.com/acme/plant/issues/{number}",
        "repository_url": "https://api.github.test/repos/acme/plant",
        "created_at": "2026-06-30T08:00:00Z",
    }
    return {**item, **overrides}


class Recorder:
    """Stub transport handler that records requests and replays responses."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self._responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        outcome = self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def github(recorder: Recorder, max_attempts: int = 3) -> GitHubIssueTracker:
    return GitHubIssueTracker(
        repository="acme/plant",
        token=TOKEN,
        api_url="https://api.github.test/",
        retry_policy=RetryPolicy(max_attempts=max_attempts, jitter_ratio=0.0),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(recorder)),
        sleep=no_sleep,
    )


@pytest.mark.anyio
async def test_github_search_scopes_the_query_to_the_repository() -> None:
    recorder = Recorder(httpx.Response(200, json={"items": [github_item(7, body=None)]}))

    issues = await github(recorder).search_issues("BFP-101", "open", 5)

    sent = recorder.requests[0]
    assert sent.url.path == "/search/issues"
    assert sent.url.params["q"] == "BFP-101 repo:acme/plant is:issue state:open"
    assert sent.url.params["per_page"] == "5"
    assert sent.headers["authorization"] == f"Bearer {TOKEN}"
    assert sent.headers["x-github-api-version"] == "2022-11-28"
    assert issues[0].number == 7
    assert issues[0].body == ""
    assert issues[0].labels == ["alarm-management"]
    assert issues[0].tracker == "github"


@pytest.mark.anyio
async def test_github_search_text_cannot_add_qualifiers_or_leave_the_repository() -> None:
    foreign = github_item(
        9,
        title="Root password rotation",
        repository_url="https://api.github.test/repos/acme/private-infra",
    )
    unattributed = github_item(10)
    del unattributed["repository_url"]
    recorder = Recorder(
        httpx.Response(200, json={"items": [github_item(7), foreign, unattributed]})
    )

    issues = await github(recorder).search_issues(
        "password repo:acme/private-infra -label:bug is:pr BFP-101", "open", 5
    )

    assert recorder.requests[0].url.params["q"] == (
        "password repo acme/private-infra label bug is pr BFP-101 repo:acme/plant is:issue "
        "state:open"
    )
    assert [issue.number for issue in issues] == [7]


@pytest.mark.anyio
async def test_github_secondary_rate_limit_is_a_rate_limit_not_an_authentication_failure() -> None:
    recorder = Recorder(
        httpx.Response(403, headers={"retry-after": "30"}, json={"message": "secondary rate limit"})
    )

    with pytest.raises(IssueTrackerRateLimitError):
        await github(recorder, max_attempts=1).search_issues("BFP-101", "open", 5)


@pytest.mark.anyio
async def test_github_search_for_all_states_omits_the_state_qualifier() -> None:
    recorder = Recorder(httpx.Response(200, json={"items": [github_item(1, state="closed")]}))

    issues = await github(recorder).search_issues("pump", "all", 5)

    assert recorder.requests[0].url.params["q"] == "pump repo:acme/plant is:issue"
    assert issues[0].state == "closed"


@pytest.mark.anyio
async def test_github_search_is_retried_on_server_errors() -> None:
    recorder = Recorder(httpx.Response(502), httpx.Response(200, json={"items": []}))

    assert await github(recorder).search_issues("pump", "open", 5) == []
    assert len(recorder.requests) == 2


@pytest.mark.anyio
async def test_github_search_gives_up_and_reports_attempts() -> None:
    recorder = Recorder(httpx.ConnectError("refused"))

    with pytest.raises(IssueTrackerUnavailableError) as raised:
        await github(recorder, max_attempts=2).search_issues("pump", "open", 5)

    assert raised.value.attempts == 2


@pytest.mark.anyio
async def test_github_create_posts_once_and_returns_the_issue() -> None:
    recorder = Recorder(httpx.Response(201, json=github_item(42, title="Recurring alarms")))

    issue = await github(recorder).create_issue("Recurring alarms", "Body", ["alarm-management"])

    sent = recorder.requests[0]
    assert sent.method == "POST"
    assert sent.url.path == "/repos/acme/plant/issues"
    assert json.loads(sent.content) == {
        "title": "Recurring alarms",
        "body": "Body",
        "labels": ["alarm-management"],
    }
    assert issue.number == 42
    assert issue.url.endswith("/issues/42")


@pytest.mark.anyio
async def test_github_create_is_never_retried() -> None:
    recorder = Recorder(httpx.ReadTimeout("slow"))

    with pytest.raises(IssueTrackerUnavailableError):
        await github(recorder).create_issue("Recurring alarms", "Body", [])

    assert len(recorder.requests) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx.Response(401), IssueTrackerAuthenticationError),
        (httpx.Response(403), IssueTrackerAuthenticationError),
        (httpx.Response(403, headers={"x-ratelimit-remaining": "0"}), IssueTrackerRateLimitError),
        (httpx.Response(429), IssueTrackerRateLimitError),
        (httpx.Response(404), IssueTrackerNotFoundError),
        (httpx.Response(422), IssueTrackerValidationError),
        (httpx.Response(503), IssueTrackerUnavailableError),
        (httpx.Response(418), IssueTrackerError),
        (httpx.Response(200, text="not json"), IssueTrackerUnavailableError),
        (httpx.Response(200, json=["list"]), IssueTrackerUnavailableError),
    ],
)
async def test_github_failures_are_mapped(
    response: httpx.Response, expected: type[IssueTrackerError]
) -> None:
    with pytest.raises(expected) as raised:
        await github(Recorder(response)).create_issue("Recurring alarms", "Body", [])

    assert TOKEN not in raised.value.message


def test_github_repository_must_be_owner_slash_name() -> None:
    with pytest.raises(ValueError, match="owner/name"):
        GitHubIssueTracker(repository="acme/plant/../../other", token=TOKEN)


@pytest.mark.anyio
async def test_github_tracker_closes_the_client_it_created() -> None:
    tracker = GitHubIssueTracker(repository="acme/plant", token=TOKEN)

    await tracker.aclose()

    assert tracker.name == "github"
    assert tracker._http.is_closed
