"""The interface every issue tracker back end implements."""

from collections.abc import Sequence
from typing import Protocol

from connectors.issues.models import Issue, IssueStateFilter


class IssueTracker(Protocol):
    """Search and create issues, whichever system stores them."""

    @property
    def name(self) -> str:
        """Short name of the back end, reported with every issue."""
        ...

    async def search_issues(self, query: str, state: IssueStateFilter, limit: int) -> list[Issue]:
        """Return issues whose title or body matches ``query``, newest first."""
        ...

    async def create_issue(self, title: str, body: str, labels: Sequence[str]) -> Issue:
        """File a new issue and return it."""
        ...

    async def aclose(self) -> None:
        """Release any resources held by the back end."""
        ...
