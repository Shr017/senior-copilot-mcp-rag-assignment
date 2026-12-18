"""Data models shared by ingestion and retrieval.

These are the shapes that cross the package boundary: document metadata read
from files, the chunk stored in the vector index, the filters and context a
caller sends with a query, and the result a caller receives.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

GENERAL_ASSET_CLASS = "general"
ALL_SITES = "all"


class DocumentType(StrEnum):
    """The controlled vocabulary of document kinds in the corpus."""

    OPERATING_PROCEDURE = "operating_procedure"
    TROUBLESHOOTING_GUIDE = "troubleshooting_guide"
    ALARM_PHILOSOPHY = "alarm_philosophy"
    OPERATOR_GUIDELINE = "operator_guideline"
    MAINTENANCE_GUIDE = "maintenance_guide"
    SAFETY_INSTRUCTION = "safety_instruction"
    ESCALATION_PROCEDURE = "escalation_procedure"
    KNOWLEDGE_ARTICLE = "knowledge_article"
    ENGINEERING_STANDARD = "engineering_standard"
    TICKET_RESOLUTION_NOTES = "ticket_resolution_notes"
    VENDOR_BULLETIN = "vendor_bulletin"


class DocumentStatus(StrEnum):
    """Whether a document revision is the one in force."""

    CURRENT = "current"
    SUPERSEDED = "superseded"


class ConfidenceLevel(StrEnum):
    """How well the corpus supports a query."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class IngestionAction(StrEnum):
    """What an ingestion run did with one document."""

    ADDED = "added"
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    REMOVED = "removed"
    FAILED = "failed"


def _lower_all(values: object) -> object:
    if isinstance(values, list):
        return [value.strip().lower() if isinstance(value, str) else value for value in values]
    return values


def _upper_all(values: object) -> object:
    if isinstance(values, list):
        return [value.strip().upper() if isinstance(value, str) else value for value in values]
    return values


AssetClasses = Annotated[list[str], BeforeValidator(_lower_all)]
AssetTags = Annotated[list[str], BeforeValidator(_upper_all)]


class DocumentMetadata(BaseModel):
    """The metadata of one document revision, from front matter or a sidecar file.

    ``doc_id`` is the controlled document number and is shared by every
    revision of the document; a revision is identified by ``doc_id`` together
    with ``revision``. Asset classes are stored in lower case and asset tags in
    upper case so that comparisons need no further normalisation.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, coerce_numbers_to_str=True)

    doc_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    doc_type: DocumentType
    asset_classes: AssetClasses
    applies_to: AssetTags
    site: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    effective_date: date
    status: DocumentStatus
    owner: str = Field(min_length=1)
    supersedes: str | None = None


class Chunk(BaseModel):
    """One passage of a document as it is stored in the vector index.

    ``content_hash`` and ``embedding_model`` describe the document and the
    embedding space the chunk was indexed with. Ingestion compares them with
    the files on disk to decide what needs re-indexing, so no separate state
    file is needed.
    """

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    chunk_index: int
    source_file: str
    content_hash: str
    embedding_model: str
    metadata: DocumentMetadata
    section_path: list[str]
    start_line: int
    end_line: int
    page: int | None = None
    text: str
    injection_findings: list[str] = Field(default_factory=list)

    @property
    def quarantined(self) -> bool:
        """Return True when the injection scanner flagged this chunk."""
        return bool(self.injection_findings)

    def searchable_text(self) -> str:
        """Return the text that is embedded and indexed for lexical search.

        The document number, the title and the heading path are placed before
        the passage so that a short passage still says what it is about.
        """
        header = f"{self.metadata.doc_id} {self.metadata.title}"
        if self.section_path:
            header = f"{header}\n{' > '.join(self.section_path)}"
        return f"{header}\n\n{self.text}"


class RetrievalFilters(BaseModel):
    """Restrictions a caller places on the documents searched.

    A filter on asset class or site selects the documents that apply to it:
    documents marked ``general`` apply to every asset class and documents
    marked ``all`` apply to every site. An absent or empty list places no
    restriction.
    """

    model_config = ConfigDict(extra="forbid")

    doc_types: list[DocumentType] | None = None
    asset_classes: AssetClasses | None = None
    sites: list[str] | None = None
    include_superseded: bool = True

    def applicable_asset_classes(self) -> list[str]:
        """Return the asset classes a document may carry to pass the filter."""
        if not self.asset_classes:
            return []
        return sorted({*self.asset_classes, GENERAL_ASSET_CLASS})

    def applicable_sites(self) -> list[str]:
        """Return the site values a document may carry to pass the filter."""
        if not self.sites:
            return []
        return sorted({*self.sites, ALL_SITES})

    def matches(self, metadata: DocumentMetadata) -> bool:
        """Return True when a document with ``metadata`` passes every filter."""
        if self.doc_types and metadata.doc_type not in self.doc_types:
            return False
        classes = self.applicable_asset_classes()
        if classes and not set(classes).intersection(metadata.asset_classes):
            return False
        sites = self.applicable_sites()
        if sites and metadata.site not in sites:
            return False
        return self.include_superseded or metadata.status is not DocumentStatus.SUPERSEDED


class RetrievalContext(BaseModel):
    """What the caller already knows about the subject of the query.

    The context never excludes a document. It only moves documents that name
    the asset or its class up the ranking.
    """

    model_config = ConfigDict(extra="forbid")

    asset_tags: AssetTags = Field(default_factory=list)
    asset_classes: AssetClasses = Field(default_factory=list)


class RetrievedChunk(BaseModel):
    """A chunk returned for a query, with its scores and its citation."""

    chunk_id: str
    doc_id: str
    title: str
    doc_type: DocumentType
    revision: str
    status: DocumentStatus
    effective_date: date
    asset_classes: list[str]
    applies_to: list[str]
    site: str
    section_path: list[str]
    source_file: str
    start_line: int
    end_line: int
    page: int | None = None
    text: str
    citation: str
    dense_score: float | None = None
    lexical_score: float | None = None
    fused_score: float
    rerank_score: float
    rank: int
    quarantined: bool = False
    injection_findings: list[str] = Field(default_factory=list)


class RetrievalResult(BaseModel):
    """The answer to one retrieval query."""

    query: str
    filters: RetrievalFilters
    confidence: ConfidenceLevel
    confidence_reason: str
    chunks: list[RetrievedChunk]
    quarantined: list[RetrievedChunk]
    candidates_considered: int
    duration_ms: float


class DocumentSummary(BaseModel):
    """One indexed document revision and how many chunks it contributed."""

    source_file: str
    doc_id: str
    title: str
    doc_type: DocumentType
    revision: str
    status: DocumentStatus
    effective_date: date
    asset_classes: list[str]
    applies_to: list[str]
    site: str
    owner: str
    supersedes: str | None = None
    content_hash: str
    chunk_count: int
    quarantined_chunks: int


class DocumentIngestion(BaseModel):
    """The outcome of an ingestion run for one document."""

    source_file: str
    action: IngestionAction
    doc_id: str | None = None
    revision: str | None = None
    chunks: int = 0
    quarantined_chunks: int = 0
    error: str | None = None


class IngestionReport(BaseModel):
    """What one ingestion run found and did."""

    documents_path: str
    collection: str
    embedding_model: str
    started_at: str
    finished_at: str
    duration_ms: float
    documents: list[DocumentIngestion]
    total_chunks: int

    def files(self, action: IngestionAction) -> list[str]:
        """Return the source files that ended the run with ``action``."""
        return [entry.source_file for entry in self.documents if entry.action is action]

    @property
    def succeeded(self) -> bool:
        """Return True when no document failed."""
        return not self.files(IngestionAction.FAILED)
