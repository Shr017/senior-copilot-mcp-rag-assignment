"""Adapter from the copilot's retrieval port to the RAG package.

The ``copilot.retrieval`` package is the only part of the backend that
imports ``rag``: this module at run time, and ``rag_setup`` when the index is
built at start-up. This module translates a ``RetrievalRequest`` into the RAG
package's filters and context, runs the synchronous search in a worker thread,
and translates the result back into the copilot's own types.
"""

from typing import Any

import anyio
from pydantic import ValidationError

from copilot.retrieval.port import RetrievalOutcome, RetrievalRequest, RetrievedPassage
from rag.ingestion.injection import scan_for_injection
from rag.models import RetrievalContext, RetrievalFilters, RetrievedChunk
from rag.retrieval.service import RetrievalService


def find_instruction_like_text(text: str) -> list[str]:
    """Return the names of the injection rules that ``text`` triggers.

    These are the rules that quarantine document passages at ingestion. The
    synthesizer applies them to free text inside tool results as well.
    """
    return scan_for_injection(text)


class RagDocumentRetriever:
    """Searches the document corpus through the RAG retrieval service."""

    def __init__(self, service: RetrievalService) -> None:
        self._service = service

    async def search(self, request: RetrievalRequest) -> RetrievalOutcome:
        """Return the passages most relevant to ``request``.

        Raises:
            ValueError: If a filter names a value the corpus does not use, for
                example an unknown document type.
        """
        try:
            filters = RetrievalFilters(
                doc_types=request.doc_types,
                asset_classes=request.asset_classes,
                sites=request.sites,
                include_superseded=request.include_superseded,
            )
        except ValidationError as error:
            raise ValueError(f"invalid retrieval filter: {error.errors()[0]['msg']}") from error
        context = RetrievalContext(
            asset_tags=request.asset_tags, asset_classes=request.asset_classes or []
        )
        result = await anyio.to_thread.run_sync(
            self._service.search, request.query, filters, context, request.top_k
        )
        return RetrievalOutcome(
            query=result.query,
            confidence=result.confidence.value,
            confidence_reason=result.confidence_reason,
            passages=[_to_passage(chunk) for chunk in result.chunks],
            quarantined=[_to_passage(chunk) for chunk in result.quarantined],
            duration_ms=round(result.duration_ms, 2),
        )

    async def list_documents(self) -> list[dict[str, Any]]:
        """Return one summary per indexed document revision."""
        summaries = await anyio.to_thread.run_sync(self._service.list_documents)
        return [summary.model_dump(mode="json") for summary in summaries]


def _to_passage(chunk: RetrievedChunk) -> RetrievedPassage:
    return RetrievedPassage(
        chunk_id=chunk.chunk_id,
        doc_id=chunk.doc_id,
        title=chunk.title,
        doc_type=chunk.doc_type.value,
        revision=chunk.revision,
        status=chunk.status.value,
        section_path=list(chunk.section_path),
        source_file=chunk.source_file,
        start_line=chunk.start_line,
        end_line=chunk.end_line,
        page=chunk.page,
        citation=chunk.citation,
        text=chunk.text,
        fused_score=chunk.fused_score,
        dense_score=chunk.dense_score,
        lexical_score=chunk.lexical_score,
        quarantined=chunk.quarantined,
        injection_findings=list(chunk.injection_findings),
    )
