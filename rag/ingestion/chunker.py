"""Heading-aware chunker: split a document into passages that keep their place.

A document is first cut at its headings, so a passage never mixes two
sections. A section that is too long for one passage is cut between
paragraphs, and a paragraph that is too long is cut between sentences, list
items or table rows. A sentence is never cut.

Every passage records the heading path above it and the first and last source
line it covers, which is what a citation needs.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from rag.ingestion.loaders import DocumentFormat, SourceLine

MAX_NUMBERED_HEADING_LENGTH: Final = 80

_MARKDOWN_HEADING: Final = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_CODE_FENCE: Final = re.compile(r"^\s*(```|~~~)")
_NUMBERED_HEADING: Final = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\s+[A-Z].*$")
_HEADING_MUST_NOT_END_WITH: Final = (".", ",", ";", ":", "!", "?")
_SENTENCE_END: Final = (".", "!", "?", ":")
_SENTENCE_BREAK: Final = re.compile(r"[.!?]\s+(?=[A-Z(\[\"'])")
_LIST_NUMBER_BEFORE_BREAK: Final = re.compile(r"(?:^|\n)\s*\d{1,2}$")
_ITEM_START: Final = re.compile(r"\n(?=\s*(?:[-*+]\s|\d{1,2}[.)]\s|\|))")


class HeadingStyle(StrEnum):
    """How headings are written in a document body."""

    MARKDOWN = "markdown"
    NUMBERED = "numbered"

    @classmethod
    def for_format(cls, document_format: DocumentFormat) -> "HeadingStyle":
        """Return the heading style used by documents of ``document_format``."""
        if document_format is DocumentFormat.MARKDOWN:
            return cls.MARKDOWN
        return cls.NUMBERED


@dataclass(frozen=True, slots=True)
class Passage:
    """A piece of one section, with its position in the source document."""

    section_path: tuple[str, ...]
    start_line: int
    end_line: int
    page: int | None
    text: str


@dataclass(frozen=True, slots=True)
class _Section:
    path: tuple[str, ...]
    lines: tuple[SourceLine, ...]


@dataclass(frozen=True, slots=True)
class _Unit:
    """The smallest piece the chunker moves: a sentence, list item or table row."""

    paragraph: int
    text: str
    first_line: SourceLine
    last_line: SourceLine

    @property
    def size(self) -> int:
        return len(self.text)


class HeadingAwareChunker:
    """Split document lines into passages of a target size.

    ``chunk_size`` is the number of characters of new text a passage may hold.
    ``chunk_overlap`` is the number of characters that may be repeated from
    the end of the previous passage of the same section, so that a statement
    cut off from its context by a boundary is still found with it. Overlap is
    made of whole sentences and is added on top of the chunk size.
    """

    def __init__(self, chunk_size: int, chunk_overlap: int) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk size must be positive")
        if not 0 <= chunk_overlap < chunk_size:
            raise ValueError("chunk overlap must be zero or more and smaller than the chunk size")
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    def split(
        self,
        lines: Sequence[SourceLine],
        *,
        title: str,
        heading_style: HeadingStyle,
    ) -> list[Passage]:
        """Return the passages of a document body, in document order.

        ``title`` is the document title from the metadata. A line that only
        repeats it is skipped: the title is not a section and adds nothing to
        a passage.
        """
        passages: list[Passage] = []
        for section in _split_sections(lines, title, heading_style):
            for units in self._pack(_section_units(section.lines)):
                passages.append(_to_passage(section.path, units))
        return passages

    def _pack(self, paragraphs: list[list[_Unit]]) -> Iterator[list[_Unit]]:
        """Group the units of one section into passages.

        ``current`` holds the passage being built and ``fresh`` counts the
        characters in it that are not overlap. A paragraph is kept whole
        whenever it fits in a passage of its own.
        """
        current: list[_Unit] = []
        fresh = 0
        for paragraph in paragraphs:
            paragraph_size = sum(unit.size for unit in paragraph)
            if fresh + paragraph_size <= self._chunk_size:
                current.extend(paragraph)
                fresh += paragraph_size
                continue
            if paragraph_size <= self._chunk_size:
                yield current
                current = [*self._overlap_tail(current), *paragraph]
                fresh = paragraph_size
                continue
            for unit in paragraph:
                if fresh and fresh + unit.size > self._chunk_size:
                    yield current
                    current = self._overlap_tail(current)
                    fresh = 0
                current.append(unit)
                fresh += unit.size
        if fresh:
            yield current

    def _overlap_tail(self, units: list[_Unit]) -> list[_Unit]:
        tail: list[_Unit] = []
        size = 0
        for unit in reversed(units):
            if size + unit.size > self._chunk_overlap:
                break
            tail.insert(0, unit)
            size += unit.size
        return tail


def _split_sections(
    lines: Sequence[SourceLine], title: str, heading_style: HeadingStyle
) -> list[_Section]:
    """Cut the body at its headings and attach the heading path to each part."""
    sections: list[_Section] = []
    open_headings: list[tuple[int, str]] = []
    body: list[SourceLine] = []
    in_code_block = False
    at_boundary = True

    def close_section() -> None:
        if any(line.text.strip() for line in body):
            path = tuple(text for _, text in open_headings)
            sections.append(_Section(path, tuple(body)))
        body.clear()

    for line in lines:
        stripped = line.text.strip()
        if heading_style is HeadingStyle.MARKDOWN and _CODE_FENCE.match(line.text):
            in_code_block = not in_code_block
        heading = None
        if not in_code_block:
            heading = (
                _markdown_heading(stripped)
                if heading_style is HeadingStyle.MARKDOWN
                else _numbered_heading(stripped, at_boundary)
            )
        if heading is not None:
            close_section()
            level, text = heading
            while open_headings and open_headings[-1][0] >= level:
                open_headings.pop()
            if text != title:
                open_headings.append((level, text))
            at_boundary = True
        elif stripped == title:
            at_boundary = True
        else:
            body.append(line)
            at_boundary = not stripped or stripped.endswith(_SENTENCE_END)
    close_section()
    return sections


def _markdown_heading(stripped: str) -> tuple[int, str] | None:
    match = _MARKDOWN_HEADING.match(stripped)
    if match is None:
        return None
    return len(match.group(1)), match.group(2)


def _numbered_heading(stripped: str, at_boundary: bool) -> tuple[int, str] | None:
    """Recognise a heading such as ``4.2 Lock and tag`` in unmarked text.

    Text extracted from a PDF has no markup, and a wrapped line of a sentence
    may begin with a number and a capital. Such a line is told from a heading
    by what precedes it: a heading only starts where the previous line ended a
    sentence, was blank or was itself a heading.
    """
    if not at_boundary or len(stripped) > MAX_NUMBERED_HEADING_LENGTH:
        return None
    match = _NUMBERED_HEADING.match(stripped)
    if match is None or stripped.endswith(_HEADING_MUST_NOT_END_WITH):
        return None
    return match.group(1).count(".") + 1, stripped


def _section_units(lines: Sequence[SourceLine]) -> list[list[_Unit]]:
    """Return the units of a section, grouped by paragraph."""
    paragraphs: list[list[_Unit]] = []
    block: list[SourceLine] = []
    for line in [*lines, SourceLine(number=0, text="")]:
        if line.text.strip():
            block.append(line)
        elif block:
            paragraphs.append(_paragraph_units(len(paragraphs), block))
            block = []
    return paragraphs


def _paragraph_units(paragraph: int, lines: Sequence[SourceLine]) -> list[_Unit]:
    texts = [line.text.rstrip() for line in lines]
    text = "\n".join(texts)
    line_starts = [0]
    for line_text in texts[:-1]:
        line_starts.append(line_starts[-1] + len(line_text) + 1)

    def line_at(offset: int) -> SourceLine:
        return lines[bisect_right(line_starts, offset) - 1]

    units: list[_Unit] = []
    start = 0
    for end, next_start in [*_unit_breaks(text), (len(text), len(text))]:
        if end > start:
            units.append(_Unit(paragraph, text[start:end], line_at(start), line_at(end - 1)))
        start = next_start
    return units


def _unit_breaks(text: str) -> list[tuple[int, int]]:
    """Return where units end and the next begin, as ``(end, next_start)`` offsets.

    A unit ends at the end of a sentence and before each list item or table
    row. The full stop after a list number ("1. Check ...") does not end a
    sentence.
    """
    breaks: list[tuple[int, int]] = []
    for match in _SENTENCE_BREAK.finditer(text):
        if not _LIST_NUMBER_BEFORE_BREAK.search(text, 0, match.start()):
            breaks.append((match.start() + 1, match.end()))
    for match in _ITEM_START.finditer(text):
        breaks.append((match.start(), match.end()))
    return sorted(set(breaks))


def _to_passage(section_path: tuple[str, ...], units: Sequence[_Unit]) -> Passage:
    parts: list[str] = []
    for index, unit in enumerate(units):
        if index == 0:
            parts.append(unit.text)
        elif unit.paragraph != units[index - 1].paragraph:
            parts.append("\n\n" + unit.text)
        elif unit.first_line.number != units[index - 1].last_line.number:
            parts.append("\n" + unit.text)
        else:
            parts.append(" " + unit.text)
    return Passage(
        section_path=section_path,
        start_line=units[0].first_line.number,
        end_line=units[-1].last_line.number,
        page=units[0].first_line.page,
        text="".join(parts),
    )
