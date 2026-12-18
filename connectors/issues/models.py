"""Records of the issue tracker."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

type IssueState = Literal["open", "closed"]
type IssueStateFilter = Literal["open", "closed", "all"]


class Issue(BaseModel):
    """One issue in the tracker."""

    number: int
    title: str
    body: str
    state: IssueState
    labels: list[str]
    url: str = Field(description="Where a person can open the issue.")
    created_at: datetime
    tracker: str = Field(description="Which back end holds the issue: 'github' or 'local'.")
