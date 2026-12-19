"""An issue tracker backed by the GitHub REST API.

Searching is read-only and is retried on transient failures. Creating an
issue is not idempotent, so it is sent exactly once: a retry after a timeout
could file the same issue twice.
"""

import re
from collections.abc import Sequence
from typing import Any

import anyio
import httpx

from connectors.issues.errors import (
    IssueTrackerAuthenticationError,
    IssueTrackerError,
    IssueTrackerNotFoundError,
    IssueTrackerRateLimitError,
    IssueTrackerUnavailableError,
    IssueTrackerValidationError,
)
from connectors.issues.models import Issue, IssueStateFilter
from opskit.logging import get_logger
from opskit.retry import Retryer, RetryPolicy, Sleep

logger = get_logger(__name__)

TRACKER_NAME = "github"
DEFAULT_API_URL = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 15.0
_API_VERSION = "2022-11-28"
_REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# A colon makes "name:value" a qualifier, and a leading minus negates a term.
_QUALIFIER_SYNTAX = re.compile(r":|(?<!\S)-+")
_FIRST_ERROR_STATUS = 400
_FIRST_SERVER_ERROR_STATUS = 500
_RATE_LIMIT_STATUS = 429
_FORBIDDEN = 403
_AUTHENTICATION_STATUSES = frozenset({401, 403})
_NOT_FOUND = 404
_UNPROCESSABLE = 422


class GitHubIssueTracker:
    """Search and create issues in one GitHub repository."""

    def __init__(
        self,
        *,
        repository: str,
        token: str,
        api_url: str = DEFAULT_API_URL,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        retry_policy: RetryPolicy | None = None,
        http_client: httpx.AsyncClient | None = None,
        sleep: Sleep = anyio.sleep,
    ) -> None:
        """Create the tracker.

        Args:
            repository: ``owner/name`` of the repository that holds the issues.
            token: A token allowed to read and write issues in it.
            api_url: Root of the REST API; differs for GitHub Enterprise.
            timeout_seconds: Upper bound for one HTTP request.
            retry_policy: Backoff schedule for searches.
            http_client: An existing HTTP client to use instead of a new one.
            sleep: Awaitable used between retries; replaced in tests.

        Raises:
            ValueError: If ``repository`` is not of the form ``owner/name``.
        """
        if not _REPOSITORY_PATTERN.fullmatch(repository):
            raise ValueError("GitHub repository must have the form 'owner/name'")
        self._repository = repository
        self._api_url = api_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": _API_VERSION,
        }
        self._retry_policy = retry_policy if retry_policy is not None else RetryPolicy()
        self._sleep = sleep
        self._owns_http_client = http_client is None
        self._http = (
            http_client
            if http_client is not None
            else httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds))
        )

    @property
    def name(self) -> str:
        """Short name of the back end."""
        return TRACKER_NAME

    async def search_issues(self, query: str, state: IssueStateFilter, limit: int) -> list[Issue]:
        """Search the repository's issues by text.

        The caller's text is searched for as words. Search qualifiers in it,
        such as ``repo:other/repository``, are taken apart so that it cannot
        widen the search, and a result from any other repository is dropped.
        """
        qualifiers = [_as_plain_words(query), f"repo:{self._repository}", "is:issue"]
        if state != "all":
            qualifiers.append(f"state:{state}")
        params = {"q": " ".join(qualifiers), "per_page": str(limit), "sort": "created"}
        retryer = Retryer(
            self._retry_policy,
            lambda error: isinstance(error, IssueTrackerError) and error.retryable,
            sleep=self._sleep,
        )

        async def attempt() -> dict[str, Any]:
            return await self._request("GET", "/search/issues", params=params)

        try:
            body = await retryer.run(attempt)
        except IssueTrackerError as error:
            error.attempts = retryer.attempts
            raise
        items = body.get("items")
        if not isinstance(items, list):
            return []
        return [self._to_issue(item) for item in items if self._is_from_repository(item)]

    async def create_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        """File a new issue. Sent once; never retried."""
        created = await self._request(
            "POST",
            f"/repos/{self._repository}/issues",
            payload={"title": title, "body": body, "labels": list(labels)},
        )
        return self._to_issue(created)

    async def aclose(self) -> None:
        """Release the HTTP connection pool if this tracker created it."""
        if self._owns_http_client:
            await self._http.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            response = await self._http.request(
                method,
                f"{self._api_url}{path}",
                headers=self._headers,
                params=params,
                json=payload,
            )
        except httpx.HTTPError as error:
            raise IssueTrackerUnavailableError("GitHub could not be reached.") from error
        logger.info(
            "github_request", method=method, path=path, api_status_code=response.status_code
        )
        if response.status_code >= _FIRST_ERROR_STATUS:
            raise _error_for(response)
        try:
            body = response.json()
        except ValueError as error:
            raise IssueTrackerUnavailableError(
                "GitHub returned a response that is not JSON.", status_code=response.status_code
            ) from error
        if not isinstance(body, dict):
            raise IssueTrackerUnavailableError(
                "GitHub returned an unexpected response.", status_code=response.status_code
            )
        return body

    def _is_from_repository(self, item: Any) -> bool:
        """Return True when a search result belongs to the configured repository."""
        url = item.get("repository_url") if isinstance(item, dict) else None
        expected = f"/repos/{self._repository}".lower()
        return isinstance(url, str) and url.lower().endswith(expected)

    def _to_issue(self, item: dict[str, Any]) -> Issue:
        labels = item.get("labels") or []
        return Issue(
            number=item["number"],
            title=item["title"],
            body=item.get("body") or "",
            state="closed" if item.get("state") == "closed" else "open",
            labels=[label["name"] for label in labels if isinstance(label, dict)],
            url=item["html_url"],
            created_at=item["created_at"],
            tracker=TRACKER_NAME,
        )


def _as_plain_words(query: str) -> str:
    """Return ``query`` without anything GitHub would read as a search qualifier."""
    return " ".join(_QUALIFIER_SYNTAX.sub(" ", query).split())


def _error_for(response: httpx.Response) -> IssueTrackerError:
    """Translate a GitHub error response into the matching exception."""
    status = response.status_code
    # GitHub answers 403 both for a missing permission and for its rate
    # limits. A rate-limited answer says so in its headers: the primary limit
    # with a remaining count of zero, a secondary limit with ``retry-after``.
    rate_limited = status == _RATE_LIMIT_STATUS or (
        status == _FORBIDDEN
        and (
            response.headers.get("x-ratelimit-remaining") == "0"
            or "retry-after" in response.headers
        )
    )
    if rate_limited:
        return IssueTrackerRateLimitError("GitHub is rate limiting requests.", status_code=status)
    if status in _AUTHENTICATION_STATUSES:
        return IssueTrackerAuthenticationError(
            "GitHub rejected the configured token or it lacks permission.", status_code=status
        )
    if status == _NOT_FOUND:
        return IssueTrackerNotFoundError(
            "The GitHub repository was not found or is not visible to the token.",
            status_code=status,
        )
    if status == _UNPROCESSABLE:
        return IssueTrackerValidationError(
            "GitHub rejected the issue as invalid.", status_code=status
        )
    if status >= _FIRST_SERVER_ERROR_STATUS:
        return IssueTrackerUnavailableError(
            "GitHub is temporarily unavailable.", status_code=status
        )
    return IssueTrackerError(f"GitHub failed with status {status}.", status_code=status)
