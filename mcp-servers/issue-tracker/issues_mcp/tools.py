"""The tools of the issue-tracker MCP server."""

from typing import Any

from connectors.issues.base import IssueTracker
from connectors.issues.errors import (
    IssueTrackerAuthenticationError,
    IssueTrackerError,
    IssueTrackerNotFoundError,
    IssueTrackerRateLimitError,
    IssueTrackerUnavailableError,
    IssueTrackerValidationError,
)
from connectors.issues.models import Issue
from issues_mcp.drafting import compose_body, defuse_mentions, duplicate_query, normalise_labels
from issues_mcp.models import (
    CreateIssueInput,
    DraftIssueInput,
    DraftIssueOutput,
    SearchIssuesInput,
    SearchIssuesOutput,
)
from opskit.errors import ErrorCode, ToolError
from opskit.logging import get_logger
from opskit.mcpkit import ToolCall, ToolSpec

logger = get_logger(__name__)

_DUPLICATE_LIMIT = 5
_DUPLICATE_WARNING = "{count} open issue(s) look related. Check them before filing a new one."
_DUPLICATE_CHECK_FAILED = "Existing issues could not be checked for duplicates: {reason}"

_CODE_BY_ERROR: tuple[tuple[type[IssueTrackerError], ErrorCode], ...] = (
    (IssueTrackerUnavailableError, ErrorCode.UPSTREAM_UNAVAILABLE),
    (IssueTrackerRateLimitError, ErrorCode.RATE_LIMITED),
    (IssueTrackerAuthenticationError, ErrorCode.UNAUTHENTICATED),
    (IssueTrackerNotFoundError, ErrorCode.NOT_FOUND),
    (IssueTrackerValidationError, ErrorCode.INVALID_ARGUMENT),
)


def to_tool_error(error: IssueTrackerError) -> ToolError:
    """Return the tool error that represents an issue tracker failure."""
    code = next(
        (mapped for error_type, mapped in _CODE_BY_ERROR if isinstance(error, error_type)),
        ErrorCode.UPSTREAM_ERROR,
    )
    return ToolError(
        code, error.message, upstream_status=error.status_code, attempts=error.attempts
    )


class IssueTools:
    """Handlers for every issue tool, bound to one tracker back end."""

    def __init__(self, tracker: IssueTracker) -> None:
        self._tracker = tracker

    async def draft_issue(self, arguments: DraftIssueInput, _call: ToolCall) -> DraftIssueOutput:
        """Compose an issue and look for duplicates. Nothing is filed.

        A failing duplicate check must not prevent drafting, so its failure is
        reported as a warning in the result instead of as a tool error.
        """
        duplicates: list[Issue] = []
        warnings: list[str] = []
        try:
            duplicates = await self._tracker.search_issues(
                duplicate_query(arguments), "open", _DUPLICATE_LIMIT
            )
        except IssueTrackerError as error:
            logger.warning("duplicate_check_failed", reason=error.message)
            warnings.append(_DUPLICATE_CHECK_FAILED.format(reason=error.message))
        if duplicates:
            warnings.append(_DUPLICATE_WARNING.format(count=len(duplicates)))
        return DraftIssueOutput(
            title=defuse_mentions(arguments.title),
            body=compose_body(arguments),
            labels=normalise_labels(arguments.labels, arguments.severity),
            possible_duplicates=duplicates,
            warnings=warnings,
            tracker=self._tracker.name,
        )

    async def search_issues(
        self, arguments: SearchIssuesInput, call: ToolCall
    ) -> SearchIssuesOutput:
        """Return issues matching the query."""
        try:
            issues = await self._tracker.search_issues(
                arguments.query, arguments.state, arguments.limit
            )
        except IssueTrackerError as error:
            call.attempts = error.attempts
            raise to_tool_error(error) from error
        return SearchIssuesOutput(issues=issues, returned=len(issues), tracker=self._tracker.name)

    async def create_issue(self, arguments: CreateIssueInput, _call: ToolCall) -> Issue:
        """File the issue. Reached only with a verified approval."""
        try:
            return await self._tracker.create_issue(
                defuse_mentions(arguments.title),
                defuse_mentions(arguments.body),
                normalise_labels(arguments.labels, None),
            )
        except IssueTrackerError as error:
            raise to_tool_error(error) from error

    def specs(self) -> list[ToolSpec[Any, Any]]:
        """Return the tool specifications in the order they are listed to clients."""
        return [
            ToolSpec(
                name="draft_issue",
                title="Draft Issue",
                description=(
                    "Prepare a GitHub issue without filing it. Give the title, a summary and "
                    "the supporting facts (observations, recommended actions, references); "
                    "the server lays out the Markdown body, normalises labels and lists open "
                    "issues that look like duplicates. Use it whenever a user asks to prepare, "
                    "draft or propose an issue or ticket."
                ),
                input_model=DraftIssueInput,
                output_model=DraftIssueOutput,
                handler=self.draft_issue,
            ),
            ToolSpec(
                name="search_issues",
                title="Search Issues",
                description=(
                    "Search existing issues by words in their title or body, optionally only "
                    "open or closed ones. Use it to find whether a problem is already tracked."
                ),
                input_model=SearchIssuesInput,
                output_model=SearchIssuesOutput,
                handler=self.search_issues,
            ),
            ToolSpec(
                name="create_issue",
                title="Create Issue",
                description=(
                    "File an issue in the tracker with the given title, Markdown body and "
                    "labels. This changes data and requires an explicit human approval; "
                    "without a valid approval token the call is refused. Draft the issue "
                    "first with draft_issue and pass its title, body and labels unchanged."
                ),
                input_model=CreateIssueInput,
                output_model=Issue,
                handler=self.create_issue,
                read_only=False,
                requires_approval=True,
                idempotent=False,
            ),
        ]
