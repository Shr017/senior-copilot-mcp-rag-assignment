"""Loaders that turn a document file into numbered lines and validated metadata.

Three formats are supported. Markdown carries its metadata as YAML front
matter. Plain text and PDF carry it in a sidecar file ``<name>.meta.json``
next to the document. Whatever the format, the result is the same: the body
as a sequence of lines, each with the position a citation can point to.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

import yaml
from pydantic import ValidationError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from rag.errors import DocumentLoadError
from rag.models import DocumentMetadata

SIDECAR_SUFFIX: Final = ".meta.json"
FRONT_MATTER_FENCE: Final = "---"
# UTF-8 with or without a byte order mark; some Windows editors write one.
TEXT_ENCODING: Final = "utf-8-sig"
_DIGITS: Final = re.compile(r"\d+")


class DocumentFormat(StrEnum):
    """The source formats the loaders understand."""

    MARKDOWN = "markdown"
    TEXT = "text"
    PDF = "pdf"


FORMAT_BY_SUFFIX: Final = {
    ".md": DocumentFormat.MARKDOWN,
    ".txt": DocumentFormat.TEXT,
    ".pdf": DocumentFormat.PDF,
}


@dataclass(frozen=True, slots=True)
class SourceLine:
    """One line of a document body and where it came from.

    ``number`` is the line number in the source file for Markdown and plain
    text, and the line number in the extracted text for a PDF. ``page`` is set
    for PDFs only.
    """

    number: int
    text: str
    page: int | None = None


@dataclass(frozen=True, slots=True)
class LoadedDocument:
    """A document ready for chunking."""

    source_file: str
    format: DocumentFormat
    metadata: DocumentMetadata
    content_hash: str
    lines: tuple[SourceLine, ...]


def discover_documents(directory: Path) -> list[Path]:
    """Return the documents in ``directory`` in name order.

    Sidecar files and files of other types are ignored. Sub-directories are
    not searched: a document is identified by its file name.

    Raises:
        DocumentLoadError: If ``directory`` does not exist.
    """
    if not directory.is_dir():
        raise DocumentLoadError(f"document path {directory} is not a directory")
    return sorted(
        (
            path
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in FORMAT_BY_SUFFIX
        ),
        key=lambda path: path.name,
    )


def sidecar_path(path: Path) -> Path:
    """Return where the metadata sidecar of ``path`` is expected."""
    return path.with_name(path.stem + SIDECAR_SUFFIX)


def content_hash(path: Path) -> str:
    """Return the SHA-256 of a document together with its sidecar, if any.

    The sidecar is included so that a change of metadata alone is seen as a
    change of the document.

    Raises:
        DocumentLoadError: If the file cannot be read.
    """
    digest = hashlib.sha256()
    try:
        digest.update(path.read_bytes())
        sidecar = sidecar_path(path)
        if sidecar.is_file():
            digest.update(sidecar.read_bytes())
    except OSError as error:
        raise DocumentLoadError(f"cannot read {path.name}: {error}") from error
    return digest.hexdigest()


def load_document(path: Path) -> LoadedDocument:
    """Load one document, choosing the loader by file suffix.

    Raises:
        DocumentLoadError: If the format is unsupported, the file cannot be
            read, or its metadata is missing or invalid.
    """
    document_format = FORMAT_BY_SUFFIX.get(path.suffix.lower())
    if document_format is None:
        raise DocumentLoadError(f"unsupported document format: {path.name}")
    digest = content_hash(path)
    if document_format is DocumentFormat.MARKDOWN:
        raw_metadata, lines = _read_markdown(path)
    elif document_format is DocumentFormat.TEXT:
        raw_metadata, lines = _read_sidecar(path), _read_text(path)
    else:
        raw_metadata, lines = _read_sidecar(path), _read_pdf(path)
    return LoadedDocument(
        source_file=path.name,
        format=document_format,
        metadata=_validate_metadata(raw_metadata, path.name),
        content_hash=digest,
        lines=lines,
    )


def _read_file_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding=TEXT_ENCODING).splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise DocumentLoadError(f"cannot read {path.name}: {error}") from error


def _read_markdown(path: Path) -> tuple[Any, tuple[SourceLine, ...]]:
    file_lines = _read_file_lines(path)
    if not file_lines or file_lines[0].strip() != FRONT_MATTER_FENCE:
        raise DocumentLoadError(f"{path.name} does not start with YAML front matter")
    try:
        closing = next(
            index
            for index, line in enumerate(file_lines[1:], start=1)
            if line.strip() == FRONT_MATTER_FENCE
        )
    except StopIteration:
        raise DocumentLoadError(f"{path.name}: the front matter is not closed") from None
    try:
        raw_metadata = yaml.safe_load("\n".join(file_lines[1:closing]))
    except yaml.YAMLError as error:
        raise DocumentLoadError(f"{path.name}: invalid YAML front matter: {error}") from error
    body = tuple(
        SourceLine(number=index + 1, text=line)
        for index, line in enumerate(file_lines)
        if index > closing
    )
    return raw_metadata, body


def _read_text(path: Path) -> tuple[SourceLine, ...]:
    return tuple(
        SourceLine(number=number, text=line)
        for number, line in enumerate(_read_file_lines(path), start=1)
    )


def _read_pdf(path: Path) -> tuple[SourceLine, ...]:
    try:
        reader = PdfReader(path)
        pages = [(page.extract_text() or "").splitlines() for page in reader.pages]
    except (PyPdfError, OSError, ValueError) as error:
        raise DocumentLoadError(f"cannot read {path.name}: {error}") from error
    running_lines = _running_lines(pages)
    lines: list[SourceLine] = []
    for page_number, page_lines in enumerate(pages, start=1):
        for text in page_lines:
            if _running_key(text) not in running_lines:
                lines.append(SourceLine(number=len(lines) + 1, text=text, page=page_number))
    return tuple(lines)


def _running_key(text: str) -> str:
    return _DIGITS.sub("#", text.strip())


def _running_lines(pages: list[list[str]]) -> frozenset[str]:
    """Return the headers and footers: lines repeated on every page.

    Page numbers differ between pages, so digits are masked before lines are
    compared. A document of one page has no running lines by this definition.
    """
    if len(pages) < 2:
        return frozenset()
    keys_per_page = [{_running_key(text) for text in page if text.strip()} for page in pages]
    return frozenset(set.intersection(*keys_per_page))


def _read_sidecar(path: Path) -> Any:
    sidecar = sidecar_path(path)
    if not sidecar.is_file():
        raise DocumentLoadError(f"{path.name} has no metadata sidecar {sidecar.name}")
    try:
        return json.loads(sidecar.read_text(encoding=TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DocumentLoadError(f"cannot read {sidecar.name}: {error}") from error


def _validate_metadata(raw_metadata: Any, source_file: str) -> DocumentMetadata:
    try:
        return DocumentMetadata.model_validate(raw_metadata)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in issue['loc']) or 'document'}: {issue['msg']}"
            for issue in error.errors()
        )
        raise DocumentLoadError(f"{source_file}: invalid metadata ({problems})") from error
