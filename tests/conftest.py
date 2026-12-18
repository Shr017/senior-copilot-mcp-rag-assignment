"""Fixtures for tests that run the whole copilot inside the test process."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from copilot.retrieval.port import DocumentRetriever
from support.app import build_backend, build_corpus_retriever, build_simulator

type BackendFactory = Callable[..., AbstractContextManager[TestClient]]


@pytest.fixture(scope="session")
def corpus_retriever() -> DocumentRetriever:
    """The real document corpus, ingested once into an in-memory index."""
    return build_corpus_retriever()


@pytest.fixture
def simulator() -> FastAPI:
    """A fresh Alarm API simulator, so injected faults never leak between tests."""
    return build_simulator()


@pytest.fixture
def backend(
    simulator: FastAPI, corpus_retriever: DocumentRetriever, tmp_path: Path
) -> BackendFactory:
    """Return a factory for a running backend over the in-process stack.

    Keyword arguments are passed on to ``build_backend``, so a test can take a
    server down or plug in a scripted language model.
    """

    @contextmanager
    def start(**options: Any) -> Iterator[TestClient]:
        app = build_backend(
            simulator=simulator,
            retriever=corpus_retriever,
            issue_store=tmp_path / "issues.json",
            **options,
        )
        with TestClient(app) as client:
            yield client

    return start


@pytest.fixture
def client(backend: BackendFactory) -> Iterator[TestClient]:
    """A running backend in offline mode with every server available."""
    with backend() as running:
        yield running
