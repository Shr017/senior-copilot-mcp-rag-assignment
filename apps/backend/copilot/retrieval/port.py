"""The retrieval port: what the copilot asks of the RAG subsystem.

The orchestration code depends on this interface, not on the retrieval
implementation. The RAG package can therefore change its index or its ranking
without touching planning or execution, and tests can substitute a scripted
retriever.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, Field

from copilot.domain.evidence import RetrievalConfidence


@dataclass(frozen=True, slots=True)
class RetrievalRequest:
    """One search of the document corpus.

    The first four fields restrict which documents are eligible. ``asset_tags``
    does not restrict anything; it lets the ranking prefer documents written
    for those assets.
    """

    query: str
    doc_types: list[str] | None = None
    asset_classes: list[str] | None = None
    sites: list[str] | None = None
    include_superseded: bool = True
    asset_tags: list[str] = field(default_factory=list)
    top_k: int | None = None


class RetrievedPassage(BaseModel):
    """One passage returned by a search, with everything needed to cite it."""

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
    citation: str
    text: str
    fused_score: float
    dense_score: float | None = None
    lexical_score: float | None = None
    quarantined: bool = False
    injection_findings: list[str] = Field(default_factory=list)


class RetrievalOutcome(BaseModel):
    """The result of one search."""

    query: str
    confidence: RetrievalConfidence
    confidence_reason: str
    passages: list[RetrievedPassage] = Field(default_factory=list)
    quarantined: list[RetrievedPassage] = Field(
        default_factory=list,
        description="Passages withheld because they contain instruction-like text.",
    )
    duration_ms: float = 0.0


class DocumentRetriever(Protocol):
    """Searches the document corpus."""

    async def search(self, request: RetrievalRequest) -> RetrievalOutcome:
        """Return the passages most relevant to ``request``."""
        ...

    async def list_documents(self) -> list[dict[str, Any]]:
        """Return one summary per indexed document."""
        ...
