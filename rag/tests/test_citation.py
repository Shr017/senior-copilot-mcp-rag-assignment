"""Tests for the citation text of a chunk."""

from collections.abc import Callable

from rag.models import Chunk
from rag.retrieval.citation import format_citation


def test_citation_names_document_revision_section_file_and_lines(
    make_chunk: Callable[..., Chunk],
) -> None:
    chunk = make_chunk(
        source_file="sop-bfp-001-rev-c.md",
        doc_id="SOP-BFP-001",
        revision="C",
        section_path=("4 Alarm response", "4.2 Low Suction Pressure"),
        start_line=67,
        end_line=83,
    )

    assert format_citation(chunk) == (
        'SOP-BFP-001 rev C, section "4.2 Low Suction Pressure" (sop-bfp-001-rev-c.md, lines 67-83)'
    )


def test_citation_of_a_single_line_says_line(make_chunk: Callable[..., Chunk]) -> None:
    chunk = make_chunk(section_path=("1 Purpose",), start_line=20, end_line=20)

    assert format_citation(chunk) == 'DOC-001 rev A, section "1 Purpose" (doc-001.md, line 20)'


def test_citation_of_a_pdf_chunk_gives_the_page(make_chunk: Callable[..., Chunk]) -> None:
    chunk = make_chunk(
        source_file="saf-005.pdf",
        doc_id="SAF-005",
        revision="B",
        section_path=("4 Isolation sequence", "4.3 Lock and tag"),
        start_line=41,
        end_line=45,
        page=2,
    )

    assert (
        format_citation(chunk) == 'SAF-005 rev B, section "4.3 Lock and tag" (saf-005.pdf, page 2)'
    )


def test_citation_without_a_section_omits_it(make_chunk: Callable[..., Chunk]) -> None:
    chunk = make_chunk(section_path=(), start_line=15, end_line=16)

    assert format_citation(chunk) == "DOC-001 rev A (doc-001.md, lines 15-16)"
