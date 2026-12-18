"""Tests for the ingestion command line."""

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from rag.ingestion.__main__ import main


@pytest.fixture
def cli_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    """Point the command at the hashing embedder and a private index directory.

    The command installs its own handler on the root logger. The handler is
    removed again afterwards, because it writes to a stream that pytest closes
    when the test ends.
    """
    index = tmp_path / "index"
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hashing")
    monkeypatch.setenv("VECTOR_STORE_PATH", str(index))
    monkeypatch.setenv("VECTOR_COLLECTION", "cli_documents")
    monkeypatch.delenv("VECTOR_STORE_URL", raising=False)
    monkeypatch.delenv("DOCUMENT_PATH", raising=False)
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield index
    root.handlers[:] = handlers
    root.setLevel(level)


def test_cli_indexes_the_corpus_and_prints_a_report(
    cli_environment: Path, corpus_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["--documents", str(corpus_copy)])

    output = capsys.readouterr().out
    assert status == 0
    assert "Ingestion report" in output
    assert "added 14, updated 0, unchanged 0, removed 0, failed 0" in output
    assert "hashing-2048" in output
    assert "1 quarantined" in output
    assert "SOP-BFP-001 rev C" in output
    assert "saf-005.pdf" in output
    assert cli_environment.is_dir()


def test_cli_second_run_reports_everything_unchanged(
    cli_environment: Path, corpus_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--documents", str(corpus_copy)])
    capsys.readouterr()

    status = main(["--documents", str(corpus_copy)])

    assert status == 0
    assert "added 0, updated 0, unchanged 14, removed 0, failed 0" in capsys.readouterr().out


def test_cli_rebuild_indexes_everything_again(
    cli_environment: Path, corpus_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--documents", str(corpus_copy)])
    capsys.readouterr()

    status = main(["--documents", str(corpus_copy), "--rebuild"])

    assert status == 0
    assert "added 14, updated 0, unchanged 0, removed 0, failed 0" in capsys.readouterr().out


def test_cli_reads_the_documents_directory_from_the_environment(
    cli_environment: Path,
    corpus_copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DOCUMENT_PATH", str(corpus_copy))

    status = main([])

    assert status == 0
    assert str(corpus_copy) in capsys.readouterr().out


def test_cli_exits_non_zero_and_names_the_document_that_failed(
    cli_environment: Path, corpus_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (corpus_copy / "broken.md").write_text("# No front matter\n", encoding="utf-8")

    status = main(["--documents", str(corpus_copy)])

    output = capsys.readouterr().out
    assert status == 1
    assert "failed 1" in output
    assert "error: broken.md does not start with YAML front matter" in output


def test_cli_exits_non_zero_when_the_documents_directory_is_missing(
    cli_environment: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["--documents", str(tmp_path / "absent")])

    captured = capsys.readouterr()
    assert status == 1
    assert "not a directory" in captured.err
    assert "Ingestion report" not in captured.out


def test_cli_exits_non_zero_on_invalid_configuration(
    cli_environment: Path,
    corpus_copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("EMBEDDING_PROVIDER", "telepathy")

    status = main(["--documents", str(corpus_copy)])

    assert status == 1
    assert "invalid configuration" in capsys.readouterr().err
