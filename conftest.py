"""Pytest configuration shared by every test directory."""

import pytest


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio only; the services never use trio."""
    return "asyncio"
