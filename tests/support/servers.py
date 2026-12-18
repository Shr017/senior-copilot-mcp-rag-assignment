"""Run an ASGI application on a real local port for the duration of a test.

Integration tests talk to the services over HTTP exactly as the composed
system does. Each server runs in its own thread with its own event loop, on a
port chosen by the operating system.
"""

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import uvicorn

_STARTUP_TIMEOUT_SECONDS = 15.0
_POLL_INTERVAL_SECONDS = 0.02
LOCALHOST = "127.0.0.1"


def find_free_port() -> int:
    """Ask the operating system for a port that is free right now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((LOCALHOST, 0))
        return int(probe.getsockname()[1])


@contextmanager
def serve_in_thread(app: Any, port: int | None = None) -> Iterator[str]:
    """Serve ``app`` in a background thread and yield its base URL.

    The server is stopped and its thread joined when the block exits.
    """
    chosen_port = port if port is not None else find_free_port()
    config = uvicorn.Config(
        app,
        host=LOCALHOST,
        port=chosen_port,
        log_config=None,
        access_log=False,
        lifespan="on",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name=f"test-server-{chosen_port}", daemon=True)
    thread.start()
    deadline = time.monotonic() + _STARTUP_TIMEOUT_SECONDS
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError(f"test server on port {chosen_port} did not start")
        time.sleep(_POLL_INTERVAL_SECONDS)
    try:
        yield f"http://{LOCALHOST}:{chosen_port}"
    finally:
        server.should_exit = True
        thread.join(timeout=_STARTUP_TIMEOUT_SECONDS)
