"""Tests for the document loaders, one group per source format."""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from rag.errors import DocumentLoadError
from rag.ingestion.loaders import (
    DocumentFormat,
    content_hash,
    discover_documents,
    load_document,
)
from rag.models import DocumentStatus, DocumentType

SIDECAR = {
    "doc_id": "TXT-001",
    "title": "Plain Notes",
    "doc_type": "ticket_resolution_notes",
    "asset_classes": ["Pump"],
    "applies_to": ["bfp-101"],
    "site": "all",
    "revision": "A",
    "effective_date": "2026-02-01",
    "status": "current",
    "owner": "Reliability Engineering",
}

EXPECTED_CORPUS_FILES = [
    "aph-001.md",
    "eng-std-010.md",
    "esc-006.md",
    "kba-007.md",
    "mnt-motor-009.md",
    "mnt-pump-004.md",
    "opg-alm-003.md",
    "saf-005.pdf",
    "sop-bfp-001-rev-b.md",
    "sop-bfp-001-rev-c.md",
    "trn-011.txt",
    "tsg-comp-008.md",
    "tsg-pump-002.md",
    "vnd-012.md",
]


def _write_text_document(folder: Path, sidecar: dict[str, object] | None = None) -> Path:
    path = folder / "notes.txt"
    path.write_text("1 First\n\nBody line.\n", encoding="utf-8", newline="\n")
    if sidecar is not None:
        (folder / "notes.meta.json").write_text(json.dumps(sidecar), encoding="utf-8")
    return path


def test_markdown_loader_reads_front_matter(write_markdown: Callable[..., Path]) -> None:
    path = write_markdown("doc.md", "\n# Test Document\n\nBody.\n", revision="C")

    document = load_document(path)

    assert document.format is DocumentFormat.MARKDOWN
    assert document.source_file == "doc.md"
    assert document.metadata.doc_id == "DOC-001"
    assert document.metadata.doc_type is DocumentType.OPERATING_PROCEDURE
    assert document.metadata.revision == "C"
    assert document.metadata.effective_date == date(2026, 1, 5)
    assert document.metadata.status is DocumentStatus.CURRENT
    assert document.metadata.applies_to == ["BFP-101"]
    assert document.metadata.supersedes is None


def test_markdown_loader_numbers_body_lines_as_in_the_file(
    write_markdown: Callable[..., Path],
) -> None:
    path = write_markdown("doc.md", "\n# Test Document\n\nBody.\n")
    file_lines = path.read_text(encoding="utf-8").splitlines()

    document = load_document(path)

    assert document.lines[0].number == 13
    assert all(line.text == file_lines[line.number - 1] for line in document.lines)
    assert all(line.page is None for line in document.lines)
    assert not any(line.text.startswith("doc_id") for line in document.lines)


def test_markdown_loader_accepts_a_byte_order_mark(write_markdown: Callable[..., Path]) -> None:
    path = write_markdown("bom.md", "\n## 1 Purpose\n\nBody.\n")
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())

    document = load_document(path)

    assert document.metadata.doc_id == "DOC-001"
    assert document.lines[-1].text == "Body."


def test_markdown_loader_rejects_missing_front_matter(tmp_path: Path) -> None:
    path = tmp_path / "bare.md"
    path.write_text("# No metadata\n\nBody.\n", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match="front matter"):
        load_document(path)


def test_markdown_loader_rejects_unterminated_front_matter(tmp_path: Path) -> None:
    path = tmp_path / "open.md"
    path.write_text("---\ndoc_id: X-1\n\n# Title\n", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match="front matter"):
        load_document(path)


def test_markdown_loader_rejects_invalid_yaml(tmp_path: Path) -> None:
    path = tmp_path / "broken.md"
    path.write_text("---\ndoc_id: [unclosed\n---\nBody.\n", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match=r"broken\.md"):
        load_document(path)


def test_markdown_loader_rejects_unknown_and_missing_keys(tmp_path: Path) -> None:
    path = tmp_path / "keys.md"
    path.write_text("---\ndoc_id: X-1\ncolour: blue\n---\nBody.\n", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match="metadata"):
        load_document(path)


def test_text_loader_reads_sidecar_metadata(tmp_path: Path) -> None:
    path = _write_text_document(tmp_path, SIDECAR)

    document = load_document(path)

    assert document.format is DocumentFormat.TEXT
    assert document.metadata.doc_id == "TXT-001"
    assert document.metadata.asset_classes == ["pump"]
    assert document.metadata.applies_to == ["BFP-101"]
    assert [(line.number, line.text) for line in document.lines] == [
        (1, "1 First"),
        (2, ""),
        (3, "Body line."),
    ]


def test_text_loader_rejects_missing_sidecar(tmp_path: Path) -> None:
    path = _write_text_document(tmp_path)

    with pytest.raises(DocumentLoadError, match=r"notes\.meta\.json"):
        load_document(path)


def test_text_loader_rejects_invalid_sidecar_json(tmp_path: Path) -> None:
    path = _write_text_document(tmp_path)
    (tmp_path / "notes.meta.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match=r"notes\.meta\.json"):
        load_document(path)


def test_pdf_loader_records_pages_and_drops_running_footer(corpus_dir: Path) -> None:
    document = load_document(corpus_dir / "saf-005.pdf")

    pages = sorted({line.page for line in document.lines if line.page is not None})
    texts = [line.text for line in document.lines]

    assert document.format is DocumentFormat.PDF
    assert document.metadata.doc_id == "SAF-005"
    assert document.metadata.doc_type is DocumentType.SAFETY_INSTRUCTION
    assert len(pages) >= 2
    assert pages[0] == 1
    assert all(line.page is not None for line in document.lines)
    assert [line.number for line in document.lines] == list(range(1, len(document.lines) + 1))
    assert "1 Purpose" in texts
    assert "4.4 Prove the isolation" in texts
    assert not any("| Page" in text for text in texts)


def test_pdf_loader_rejects_a_file_that_is_not_a_pdf(tmp_path: Path) -> None:
    path = tmp_path / "fake.pdf"
    path.write_bytes(b"this is not a pdf")
    (tmp_path / "fake.meta.json").write_text(json.dumps(SIDECAR), encoding="utf-8")

    with pytest.raises(DocumentLoadError, match=r"fake\.pdf"):
        load_document(path)


def test_load_document_rejects_unsupported_format(tmp_path: Path) -> None:
    path = tmp_path / "sheet.csv"
    path.write_text("a,b\n", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match="unsupported"):
        load_document(path)


def test_content_hash_is_stable_and_follows_document_and_sidecar(tmp_path: Path) -> None:
    path = _write_text_document(tmp_path, SIDECAR)
    original = content_hash(path)

    assert content_hash(path) == original
    assert load_document(path).content_hash == original

    (tmp_path / "notes.meta.json").write_text(
        json.dumps({**SIDECAR, "revision": "B"}), encoding="utf-8"
    )
    after_sidecar_change = content_hash(path)
    path.write_text("1 First\n\nChanged line.\n", encoding="utf-8", newline="\n")

    assert after_sidecar_change != original
    assert content_hash(path) != after_sidecar_change


def test_discover_documents_lists_supported_files_in_name_order(tmp_path: Path) -> None:
    for name in ("b.md", "a.txt", "a.meta.json", "c.pdf", "notes.csv", "README"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    (tmp_path / "sub").mkdir()

    assert [path.name for path in discover_documents(tmp_path)] == ["a.txt", "b.md", "c.pdf"]


def test_discover_documents_rejects_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(DocumentLoadError, match="not a directory"):
        discover_documents(tmp_path / "absent")


def test_corpus_has_the_planned_documents_and_every_one_loads(corpus_dir: Path) -> None:
    paths = discover_documents(corpus_dir)

    documents = [load_document(path) for path in paths]

    assert [path.name for path in paths] == EXPECTED_CORPUS_FILES
    assert {document.metadata.doc_type for document in documents} == set(DocumentType)
    assert all(document.lines for document in documents)


def test_corpus_marks_only_revision_b_of_the_feed_pump_procedure_superseded(
    corpus_dir: Path,
) -> None:
    documents = [load_document(path) for path in discover_documents(corpus_dir)]

    superseded = [
        (document.metadata.doc_id, document.metadata.revision)
        for document in documents
        if document.metadata.status is DocumentStatus.SUPERSEDED
    ]
    current = load_document(corpus_dir / "sop-bfp-001-rev-c.md").metadata

    assert superseded == [("SOP-BFP-001", "B")]
    assert current.revision == "C"
    assert current.supersedes == "SOP-BFP-001 rev B"
