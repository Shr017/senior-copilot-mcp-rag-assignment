"""Evidence: what the answer is allowed to rest on.

Tool evidence is structured data returned by MCP tools. Document evidence is
text retrieved from the corpus. Each item has an identifier (``T1``, ``D1``)
and the answer may cite only those identifiers.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

type RetrievalConfidence = Literal["high", "medium", "low", "none"]

TOOL_PREFIX = "T"
DOCUMENT_PREFIX = "D"
# The status of a document revision that a newer revision has replaced.
SUPERSEDED = "superseded"


class ToolEvidence(BaseModel):
    """The result of one completed tool step."""

    id: str
    step_id: str
    server: str
    tool: str
    purpose: str
    arguments: dict[str, Any]
    output: Any
    trace_id: str | None = None


class DocumentEvidence(BaseModel):
    """One retrieved chunk of a document."""

    id: str
    step_id: str
    chunk_id: str
    doc_id: str
    title: str
    doc_type: str
    revision: str
    status: str
    section_path: list[str]
    source_file: str
    start_line: int | None = None
    end_line: int | None = None
    page: int | None = None
    citation: str = Field(description="Human-readable reference to the source passage.")
    text: str
    fused_score: float
    dense_score: float | None = None
    lexical_score: float | None = None
    quarantined: bool = False
    injection_findings: list[str] = Field(default_factory=list)


class Conflict(BaseModel):
    """Two pieces of evidence that disagree, and which one prevails."""

    description: str
    evidence_ids: list[str]


class EvidenceBundle(BaseModel):
    """All evidence gathered in one run."""

    tools: list[ToolEvidence] = Field(default_factory=list)
    documents: list[DocumentEvidence] = Field(default_factory=list)
    quarantined: list[DocumentEvidence] = Field(
        default_factory=list,
        description="Chunks withheld from the model because they contain instruction-like text.",
    )
    conflicts: list[Conflict] = Field(default_factory=list)
    gaps: list[str] = Field(
        default_factory=list, description="What could not be obtained, and why."
    )
    awaiting_approval: list[str] = Field(
        default_factory=list,
        description="Writes that wait for the user's approval, each as 'server.tool'.",
    )
    retrieval_confidence: RetrievalConfidence | None = None
    retrieval_query: str | None = None

    def identifiers(self) -> set[str]:
        """Return every identifier an answer may cite."""
        return {item.id for item in self.tools} | {item.id for item in self.documents}
