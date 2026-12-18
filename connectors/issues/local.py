"""An issue tracker that keeps its issues in a local JSON file.

It implements the same interface as the GitHub back end, so the whole issue
workflow, including approval-gated creation, can be run and demonstrated
without network access or a GitHub token.
"""

import json
import threading
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import anyio

from connectors.issues.errors import IssueTrackerUnavailableError
from connectors.issues.models import Issue, IssueStateFilter
from opskit.timeutil import utc_now

TRACKER_NAME = "local"
_URL_TEMPLATE = "local://issues/{number}"


class LocalIssueTracker:
    """File-backed issue tracker for offline use."""

    def __init__(self, store_path: Path, clock: Callable[[], datetime] = utc_now) -> None:
        self._path = store_path
        self._clock = clock
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        """Short name of the back end."""
        return TRACKER_NAME

    async def search_issues(self, query: str, state: IssueStateFilter, limit: int) -> list[Issue]:
        """Return issues containing every word of ``query``, newest first."""
        return await anyio.to_thread.run_sync(self._search, query, state, limit)

    async def create_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        """Append a new issue to the store and return it."""
        return await anyio.to_thread.run_sync(self._create, title, body, list(labels))

    async def aclose(self) -> None:
        """Nothing to release."""

    def _search(self, query: str, state: IssueStateFilter, limit: int) -> list[Issue]:
        words = query.lower().split()
        with self._lock:
            issues = self._load()
        matches = [
            issue
            for issue in issues
            if (state == "all" or issue.state == state)
            and all(word in f"{issue.title}\n{issue.body}".lower() for word in words)
        ]
        matches.sort(key=lambda issue: issue.number, reverse=True)
        return matches[:limit]

    def _create(self, title: str, body: str, labels: list[str]) -> Issue:
        with self._lock:
            issues = self._load()
            number = max((issue.number for issue in issues), default=0) + 1
            issue = Issue(
                number=number,
                title=title,
                body=body,
                state="open",
                labels=labels,
                url=_URL_TEMPLATE.format(number=number),
                created_at=self._clock(),
                tracker=TRACKER_NAME,
            )
            self._save([*issues, issue])
        return issue

    def _load(self) -> list[Issue]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return [Issue.model_validate(item) for item in raw]
        except (OSError, ValueError) as error:
            raise IssueTrackerUnavailableError(
                "The local issue store could not be read."
            ) from error

    def _save(self, issues: list[Issue]) -> None:
        records: list[dict[str, Any]] = [issue.model_dump(mode="json") for issue in issues]
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(json.dumps(records, indent=2), encoding="utf-8")
            temporary.replace(self._path)
        except OSError as error:
            raise IssueTrackerUnavailableError(
                "The local issue store could not be written."
            ) from error
