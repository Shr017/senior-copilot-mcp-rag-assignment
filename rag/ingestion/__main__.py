"""Command line entry point of the ingestion pipeline.

    python -m rag.ingestion [--documents DIR] [--rebuild]

The command brings the vector index in line with the documents directory and
prints a report. The report goes to standard output and the structured log to
standard error. The exit status is 0 when every document was processed and 1
when a document failed or the run could not be completed.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from opskit.logging import configure_logging
from rag.errors import RagError
from rag.ingestion.pipeline import IngestionPipeline
from rag.models import DocumentIngestion, IngestionAction, IngestionReport
from rag.retrieval.factory import build_embedder, build_vector_store
from rag.settings import RagSettings

SERVICE_NAME: Final = "rag-ingestion"
EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
MILLISECONDS_PER_SECOND: Final = 1000.0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ingestion and return the process exit status."""
    arguments = _parse_arguments(argv)
    try:
        settings = _load_settings(arguments.documents)
    except ValidationError as error:
        print(f"error: invalid configuration: {error}", file=sys.stderr)
        return EXIT_FAILED
    configure_logging(SERVICE_NAME, settings.log_level)

    try:
        embedder = build_embedder(settings)
        store = build_vector_store(settings)
    except RagError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_FAILED
    try:
        report = IngestionPipeline(embedder, store, settings).run(rebuild=arguments.rebuild)
    except RagError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_FAILED
    finally:
        store.close()

    print(format_report(report))
    return EXIT_OK if report.succeeded else EXIT_FAILED


def format_report(report: IngestionReport) -> str:
    """Render an ingestion report as text for a terminal."""
    counts = ", ".join(f"{action.value} {len(report.files(action))}" for action in IngestionAction)
    quarantined = sum(
        entry.quarantined_chunks
        for entry in report.documents
        if entry.action is not IngestionAction.REMOVED
    )
    lines = [
        "Ingestion report",
        f"  documents:   {report.documents_path}",
        f"  collection:  {report.collection}",
        f"  embedding:   {report.embedding_model}",
        f"  result:      {counts}",
        f"  index:       {report.total_chunks} chunks, {quarantined} quarantined",
        f"  duration:    {report.duration_ms / MILLISECONDS_PER_SECOND:.2f} s",
        "",
        f"  {'ACTION':<10} {'FILE':<24} {'DOCUMENT':<20} {'CHUNKS':>6} {'QUARANTINED':>11}",
    ]
    lines.extend(_format_entry(entry) for entry in report.documents)
    return "\n".join(lines)


def _format_entry(entry: DocumentIngestion) -> str:
    document = "-" if entry.doc_id is None else f"{entry.doc_id} rev {entry.revision}"
    line = (
        f"  {entry.action.value:<10} {entry.source_file:<24} {document:<20} "
        f"{entry.chunks:>6} {entry.quarantined_chunks:>11}"
    )
    if entry.error is None:
        return line
    return f"{line}\n  {'':<10} error: {entry.error}"


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m rag.ingestion",
        description="Index the plant documents into the vector store.",
    )
    parser.add_argument(
        "--documents",
        type=Path,
        default=None,
        metavar="DIR",
        help="directory of documents to index (default: DOCUMENT_PATH or the packaged corpus)",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="drop the collection and index every document again; needed after a change "
        "of chunk size or of the embedding vector size",
    )
    return parser.parse_args(argv)


def _load_settings(documents: Path | None) -> RagSettings:
    if documents is None:
        return RagSettings()
    return RagSettings(document_path=documents)


if __name__ == "__main__":
    sys.exit(main())
