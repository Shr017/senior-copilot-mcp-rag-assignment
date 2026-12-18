"""Citations: the reference a reader needs to find a chunk in its document."""

from rag.models import Chunk


def format_citation(chunk: Chunk) -> str:
    """Return the citation of a chunk.

    The form is ``SOP-BFP-001 rev C, section "4.2 Low Suction Pressure"
    (sop-bfp-001-rev-c.md, lines 40-58)``. A chunk that has a page, which is
    the case for PDFs, is cited by page, because the line numbers of extracted
    text mean nothing to a reader of the PDF. The section is left out for text
    that stands before the first heading.
    """
    reference = f"{chunk.metadata.doc_id} rev {chunk.metadata.revision}"
    if chunk.section_path:
        reference = f'{reference}, section "{chunk.section_path[-1]}"'
    return f"{reference} ({chunk.source_file}, {_position(chunk)})"


def _position(chunk: Chunk) -> str:
    if chunk.page is not None:
        return f"page {chunk.page}"
    if chunk.start_line == chunk.end_line:
        return f"line {chunk.start_line}"
    return f"lines {chunk.start_line}-{chunk.end_line}"
