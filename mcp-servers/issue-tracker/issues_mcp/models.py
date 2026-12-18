"""Input and output contracts of the issue-tracker tools."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from connectors.issues.models import Issue, IssueStateFilter

MAX_LIST_ITEMS = 20
MAX_LABELS = 10

type Line = Annotated[str, StringConstraints(min_length=1, max_length=600)]
type Label = Annotated[str, StringConstraints(min_length=1, max_length=50)]
type IssueSeverity = Literal["low", "medium", "high", "critical"]


class RequestModel(BaseModel):
    """Base for tool inputs: unknown fields are an error, text is trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DraftIssueInput(RequestModel):
    """The facts an issue should state; the server lays them out."""

    title: str = Field(min_length=5, max_length=120, description="One-line issue title.")
    summary: str = Field(
        min_length=10,
        max_length=2000,
        description="What the problem is, in two or three sentences.",
    )
    asset_name: str | None = Field(default=None, max_length=120, description="Affected asset.")
    asset_tag: str | None = Field(default=None, max_length=40, description="Its plant tag.")
    severity: IssueSeverity | None = Field(default=None, description="Severity of the problem.")
    observations: list[Line] = Field(
        default_factory=list,
        max_length=MAX_LIST_ITEMS,
        description="Evidence, one fact per entry, e.g. 'Low Suction Pressure: 22 occurrences'.",
    )
    recommended_actions: list[Line] = Field(
        default_factory=list, max_length=MAX_LIST_ITEMS, description="What should be done."
    )
    references: list[Line] = Field(
        default_factory=list,
        max_length=MAX_LIST_ITEMS,
        description="Procedures, work orders or alarms that support the issue.",
    )
    labels: list[Label] = Field(
        default_factory=list, max_length=MAX_LABELS, description="Extra labels to apply."
    )


class DraftIssueOutput(BaseModel):
    """An issue ready for review. Nothing has been sent anywhere."""

    title: str
    body: str = Field(description="Issue body in Markdown.")
    labels: list[str]
    possible_duplicates: list[Issue] = Field(
        description="Open issues that look related; check before filing."
    )
    warnings: list[str]
    tracker: str = Field(description="Where the issue would be filed: 'github' or 'local'.")
    stored: Literal[False] = Field(
        default=False, description="Always false: drafting never files anything."
    )


class SearchIssuesInput(RequestModel):
    """Find existing issues."""

    query: str = Field(min_length=1, max_length=200, description="Words to look for.")
    state: IssueStateFilter = Field(default="open", description="Which issues to include.")
    limit: int = Field(default=10, ge=1, le=50, description="Maximum number of issues.")


class SearchIssuesOutput(BaseModel):
    """Issues matching a search, newest first."""

    issues: list[Issue]
    returned: int
    tracker: str


class CreateIssueInput(RequestModel):
    """The issue exactly as it will be filed."""

    title: str = Field(min_length=5, max_length=120, description="Issue title.")
    body: str = Field(min_length=10, max_length=20000, description="Issue body in Markdown.")
    labels: list[Label] = Field(
        default_factory=list, max_length=MAX_LABELS, description="Labels to apply."
    )
