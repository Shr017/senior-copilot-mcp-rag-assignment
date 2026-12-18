"""Tests for the heading-aware chunker: sections, sizes, overlap and positions."""

from pathlib import Path

import pytest

from rag.ingestion.chunker import HeadingAwareChunker, HeadingStyle, Passage
from rag.ingestion.loaders import DocumentFormat, SourceLine, load_document

TITLE = "Feed Pump Procedure"

SENTENCES = [
    "The first sentence introduces the pump and its duty.",
    "The second sentence gives the normal suction pressure.",
    "The third sentence gives the alarm value of the pump.",
    "The fourth sentence describes the trip at low pressure.",
    "The fifth sentence tells the operator what to check.",
    "The sixth sentence closes the paragraph with a record.",
]


def _lines(text: str, *, first_number: int = 1, page: int | None = None) -> list[SourceLine]:
    return [
        SourceLine(number=number, text=line, page=page)
        for number, line in enumerate(text.splitlines(), start=first_number)
    ]


def _split(text: str, *, size: int = 1000, overlap: int = 0) -> list[Passage]:
    chunker = HeadingAwareChunker(chunk_size=size, chunk_overlap=overlap)
    return chunker.split(_lines(text), title=TITLE, heading_style=HeadingStyle.MARKDOWN)


def _squash(text: str) -> str:
    return " ".join(text.split())


def test_split_follows_headings_and_records_section_paths() -> None:
    text = (
        "# Feed Pump Procedure\n\nIntroduction before any section.\n\n"
        "## 1 Purpose\n\nWhy the procedure exists.\n\n"
        "## 4 Alarm response\n\n### 4.1 General\n\nAcknowledge the alarm.\n\n"
        "### 4.2 Low Suction Pressure\n\nCheck the strainer.\n\n"
        "## 5 Changeover\n\nStart the standby pump.\n"
    )

    passages = _split(text)

    assert [(passage.section_path, passage.text) for passage in passages] == [
        ((), "Introduction before any section."),
        (("1 Purpose",), "Why the procedure exists."),
        (("4 Alarm response", "4.1 General"), "Acknowledge the alarm."),
        (("4 Alarm response", "4.2 Low Suction Pressure"), "Check the strainer."),
        (("5 Changeover",), "Start the standby pump."),
    ]


def test_split_records_the_source_lines_of_each_passage() -> None:
    text = (
        "## 1 Purpose\n\nFirst line of the paragraph\ncontinues here.\n\n## 2 Scope\n\nOne line.\n"
    )

    purpose, scope = _split(text)

    assert (purpose.start_line, purpose.end_line) == (3, 4)
    assert purpose.text == "First line of the paragraph\ncontinues here."
    assert (scope.start_line, scope.end_line) == (8, 8)


def test_split_ignores_headings_inside_fenced_code() -> None:
    text = "## 1 Template\n\n```text\n# not a heading\nField: value\n```\n\nAfter the block.\n"

    passages = _split(text)

    assert len(passages) == 1
    assert passages[0].section_path == ("1 Template",)
    assert "# not a heading" in passages[0].text


def test_split_emits_nothing_for_a_heading_without_body() -> None:
    passages = _split("## 3 Roles\n\n### 3.1 Supervisor\n\nApproves the plan.\n")

    assert [passage.section_path for passage in passages] == [("3 Roles", "3.1 Supervisor")]


def test_split_keeps_a_section_whole_when_it_fits() -> None:
    text = "## 1 Purpose\n\n" + " ".join(SENTENCES[:3]) + "\n\n" + " ".join(SENTENCES[3:]) + "\n"

    passages = _split(text, size=1000)

    assert len(passages) == 1
    assert passages[0].text.count("\n\n") == 1


def test_split_breaks_at_paragraph_boundaries_before_sentence_boundaries() -> None:
    first, second = " ".join(SENTENCES[:3]), " ".join(SENTENCES[3:])
    text = f"## 1 Purpose\n\n{first}\n\n{second}\n"

    passages = _split(text, size=200)

    assert [passage.text for passage in passages] == [first, second]
    assert [(passage.start_line, passage.end_line) for passage in passages] == [(3, 3), (5, 5)]


def test_split_breaks_a_long_paragraph_between_sentences_only() -> None:
    text = "## 1 Purpose\n\n" + "\n".join(SENTENCES) + "\n"

    passages = _split(text, size=120)

    assert len(passages) == 3
    assert all(passage.text.endswith(".") for passage in passages)
    assert all(passage.text.startswith("The ") for passage in passages)
    assert _squash(" ".join(passage.text for passage in passages)) == " ".join(SENTENCES)
    assert [(passage.start_line, passage.end_line) for passage in passages] == [
        (3, 4),
        (5, 6),
        (7, 8),
    ]


def test_split_repeats_trailing_sentences_as_overlap() -> None:
    text = "## 1 Purpose\n\n" + "\n".join(SENTENCES) + "\n"

    passages = _split(text, size=120, overlap=60)

    assert passages[0].text == "\n".join(SENTENCES[:2])
    assert passages[1].text == "\n".join(SENTENCES[1:4])
    assert passages[2].text == "\n".join(SENTENCES[3:6])
    assert (passages[1].start_line, passages[1].end_line) == (4, 6)


def test_split_does_not_carry_overlap_into_the_next_section() -> None:
    text = f"## 1 Purpose\n\n{SENTENCES[0]}\n\n## 2 Scope\n\n{SENTENCES[1]}\n"

    passages = _split(text, size=120, overlap=100)

    assert [passage.text for passage in passages] == [SENTENCES[0], SENTENCES[1]]


def test_split_keeps_a_sentence_longer_than_the_chunk_size_whole() -> None:
    long_sentence = "The pump " + "runs and " * 40 + "stops."
    text = f"## 1 Purpose\n\nShort start. {long_sentence} Short end.\n"

    passages = _split(text, size=100)

    assert [passage.text for passage in passages] == ["Short start.", long_sentence, "Short end."]


def test_split_does_not_separate_a_list_number_from_its_step() -> None:
    steps = [
        "1. Check that the level in the deaerator is at least 60 percent.",
        "2. Check the strainer differential pressure at the local gauge.",
        "3. Change over to the standby pump if the limit is exceeded.",
    ]
    text = "## 4 Steps\n\n" + "\n".join(steps) + "\n"

    passages = _split(text, size=80)

    assert [passage.text for passage in passages] == steps


def test_split_does_not_break_at_a_decimal_point() -> None:
    text = "## 3 Limits\n\nThe alarm is raised at 3.0 bar g. The pump trips at 2.0 bar g.\n"

    passages = _split(text, size=40)

    assert [passage.text for passage in passages] == [
        "The alarm is raised at 3.0 bar g.",
        "The pump trips at 2.0 bar g.",
    ]


def test_split_with_numbered_headings_for_plain_text_and_pdf() -> None:
    text = (
        "Feed Pump Procedure\n"
        "1 Purpose\n"
        "This instruction applies to pumps. Records are kept for\n"
        "3 Years in the archive of the site\n"
        "and are then destroyed.\n"
        "4 Isolation sequence\n"
        "4.1 Prepare\n"
        "Identify the equipment by its tag.\n"
    )
    chunker = HeadingAwareChunker(chunk_size=1000, chunk_overlap=0)

    passages = chunker.split(_lines(text, page=2), title=TITLE, heading_style=HeadingStyle.NUMBERED)

    assert [
        (passage.section_path, passage.start_line, passage.end_line) for passage in passages
    ] == [
        (("1 Purpose",), 3, 5),
        (("4 Isolation sequence", "4.1 Prepare"), 8, 8),
    ]
    assert "3 Years in the archive" in passages[0].text
    assert all(passage.page == 2 for passage in passages)


def test_split_reports_the_page_on_which_a_passage_starts() -> None:
    lines = [
        SourceLine(1, "1 Purpose", page=1),
        SourceLine(2, "The paragraph starts on the first page and", page=1),
        SourceLine(3, "ends on the second page.", page=2),
    ]
    chunker = HeadingAwareChunker(chunk_size=1000, chunk_overlap=0)

    (passage,) = chunker.split(lines, title=TITLE, heading_style=HeadingStyle.NUMBERED)

    assert passage.page == 1
    assert (passage.start_line, passage.end_line) == (2, 3)


def test_chunker_rejects_overlap_not_smaller_than_size() -> None:
    with pytest.raises(ValueError, match="overlap"):
        HeadingAwareChunker(chunk_size=100, chunk_overlap=100)


def test_heading_style_is_chosen_by_document_format() -> None:
    assert HeadingStyle.for_format(DocumentFormat.MARKDOWN) is HeadingStyle.MARKDOWN
    assert HeadingStyle.for_format(DocumentFormat.TEXT) is HeadingStyle.NUMBERED
    assert HeadingStyle.for_format(DocumentFormat.PDF) is HeadingStyle.NUMBERED


def test_corpus_passages_match_their_source_lines(corpus_dir: Path) -> None:
    chunker = HeadingAwareChunker(chunk_size=1200, chunk_overlap=200)

    for path in sorted(corpus_dir.glob("*.md")) + sorted(corpus_dir.glob("*.txt")):
        document = load_document(path)
        file_lines = path.read_text(encoding="utf-8").splitlines()
        passages = chunker.split(
            document.lines,
            title=document.metadata.title,
            heading_style=HeadingStyle.for_format(document.format),
        )

        assert passages, path.name
        for passage in passages:
            cited = "\n".join(file_lines[passage.start_line - 1 : passage.end_line])
            assert _squash(passage.text) in _squash(cited), (path.name, passage.section_path)
            assert file_lines[passage.start_line - 1].strip(), "starts on a blank line"
            assert file_lines[passage.end_line - 1].strip(), "ends on a blank line"


def test_corpus_pdf_sections_are_the_numbered_headings(corpus_dir: Path) -> None:
    document = load_document(corpus_dir / "saf-005.pdf")
    chunker = HeadingAwareChunker(chunk_size=1200, chunk_overlap=200)

    passages = chunker.split(
        document.lines, title=document.metadata.title, heading_style=HeadingStyle.NUMBERED
    )
    sections = list(dict.fromkeys(passage.section_path for passage in passages))

    assert sections == [
        ("1 Purpose",),
        ("2 Scope",),
        ("3 Roles and responsibilities", "3.1 Shift supervisor"),
        ("3 Roles and responsibilities", "3.2 Authorised isolator"),
        ("3 Roles and responsibilities", "3.3 Lock holder"),
        ("4 Isolation sequence",),
        ("4 Isolation sequence", "4.1 Prepare"),
        ("4 Isolation sequence", "4.2 Shut down and isolate"),
        ("4 Isolation sequence", "4.3 Lock and tag"),
        ("4 Isolation sequence", "4.4 Prove the isolation"),
        ("5 Additional requirements for pumps",),
        ("6 Removal of isolation and return to service",),
        ("7 Removal of a personal lock in the absence of the lock holder",),
        ("8 Records",),
    ]
    assert {passage.page for passage in passages} == {1, 2, 3}
