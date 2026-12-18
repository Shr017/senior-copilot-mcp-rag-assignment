"""The structured answer shown to the user."""

from typing import Literal

from pydantic import BaseModel, Field

type Confidence = Literal["high", "medium", "low"]
type SynthesizerName = Literal["llm", "template"]
type DraftKind = Literal["github_issue", "work_order", "escalation_summary"]


class Statement(BaseModel):
    """One sentence or short paragraph of the answer with its sources."""

    text: str
    citations: list[str] = Field(
        default_factory=list, description="Evidence identifiers that support the text."
    )
    supported: bool = Field(
        default=True, description="False when no valid citation backs the statement."
    )


class Draft(BaseModel):
    """Something prepared for the user to review, such as an issue."""

    kind: DraftKind
    title: str
    body: str
    step_id: str | None = None
    labels: list[str] = Field(default_factory=list)


class Answer(BaseModel):
    """The copilot's reply to one request."""

    summary: Statement
    findings: list[Statement] = Field(default_factory=list)
    contributing_factors: list[Statement] = Field(default_factory=list)
    recommended_actions: list[Statement] = Field(default_factory=list)
    evidence_influence: list[Statement] = Field(
        default_factory=list,
        description="How the retrieved documents shaped the recommendation.",
    )
    conflicts: list[Statement] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    confidence: Confidence = "medium"
    confidence_reason: str = ""
    drafts: list[Draft] = Field(default_factory=list)
    synthesizer: SynthesizerName = "template"

    def statements(self) -> list[Statement]:
        """Return every statement of the answer, in reading order."""
        return [
            self.summary,
            *self.findings,
            *self.contributing_factors,
            *self.recommended_actions,
            *self.evidence_influence,
            *self.conflicts,
        ]
