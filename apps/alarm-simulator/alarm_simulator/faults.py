"""Fault injection: make chosen paths fail or respond slowly on purpose.

The copilot has to cope with a source system that is slow, down or flaky. The
registry holds the faults an operator of the simulator has asked for, and the
middleware applies them to matching requests. The feature is off unless
``SIMULATOR_ENABLE_FAULTS`` is set, in which case the admin routes exist.
"""

import threading
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from http import HTTPStatus
from typing import Final

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from alarm_simulator.context import error_response
from alarm_simulator.errors import code_for_status
from opskit.logging import get_logger

MAX_FAULTS: Final = 50
ADMIN_PATH_PREFIX: Final = "/admin/"
DEFAULT_TIMEOUT_HOLD_MS: Final = 30_000
MILLISECONDS_PER_SECOND: Final = 1000
_ID_HEX_DIGITS: Final = 8

type Sleep = Callable[[float], Awaitable[None]]

logger = get_logger(__name__)


class FaultMode(StrEnum):
    """What a fault does to a matching request.

    ``ERROR`` answers at once with the configured status. ``DELAY`` waits and
    then serves the request normally. ``TIMEOUT`` holds the connection, long
    enough for a client to give up, and then answers 504.
    """

    ERROR = "error"
    DELAY = "delay"
    TIMEOUT = "timeout"


@dataclass(frozen=True, slots=True)
class Fault:
    """One injected fault.

    ``remaining`` is the number of requests the fault still applies to;
    ``None`` means it applies until the faults are cleared.
    """

    fault_id: str
    path_prefix: str
    mode: FaultMode
    status_code: int
    delay_ms: int
    remaining: int | None


class FaultLimitError(Exception):
    """The registry already holds the maximum number of faults."""


class FaultRegistry:
    """The faults currently in force; safe to use from several threads."""

    def __init__(self, max_faults: int = MAX_FAULTS) -> None:
        self._max_faults = max_faults
        self._faults: dict[str, Fault] = {}
        self._lock = threading.Lock()

    def add(
        self,
        path_prefix: str,
        mode: FaultMode,
        status_code: int,
        delay_ms: int,
        remaining: int | None,
    ) -> Fault:
        """Register a fault for every path that starts with ``path_prefix``.

        Raises:
            FaultLimitError: If the registry is full.
        """
        fault = Fault(
            fault_id=f"fault-{uuid.uuid4().hex[:_ID_HEX_DIGITS]}",
            path_prefix=path_prefix,
            mode=mode,
            status_code=status_code,
            delay_ms=delay_ms,
            remaining=remaining,
        )
        with self._lock:
            if len(self._faults) >= self._max_faults:
                raise FaultLimitError(f"at most {self._max_faults} faults can be registered")
            self._faults[fault.fault_id] = fault
        return fault

    def list(self) -> tuple[Fault, ...]:
        """Return the registered faults, oldest first."""
        with self._lock:
            return tuple(self._faults.values())

    def clear(self) -> int:
        """Remove every fault and return how many were removed."""
        with self._lock:
            removed = len(self._faults)
            self._faults.clear()
        return removed

    def take(self, path: str) -> Fault | None:
        """Return the fault to apply to a request for ``path``, if any.

        The oldest matching fault wins. Taking a fault uses up one of its
        remaining applications, and a fault with none left is removed.
        """
        with self._lock:
            for fault in self._faults.values():
                if not path.startswith(fault.path_prefix):
                    continue
                if fault.remaining is None:
                    return fault
                if fault.remaining <= 1:
                    del self._faults[fault.fault_id]
                else:
                    self._faults[fault.fault_id] = replace(fault, remaining=fault.remaining - 1)
                return fault
        return None


class FaultInjectionMiddleware(BaseHTTPMiddleware):
    """Applies registered faults to requests before they reach a route.

    The admin routes are exempt, so a fault on ``/`` can still be removed.
    """

    def __init__(self, app: ASGIApp, registry: FaultRegistry, sleep: Sleep) -> None:
        super().__init__(app)
        self._registry = registry
        self._sleep = sleep

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Apply the matching fault, or pass the request through untouched."""
        path = request.url.path
        fault = None if path.startswith(ADMIN_PATH_PREFIX) else self._registry.take(path)
        if fault is None:
            return await call_next(request)
        logger.warning("fault_injected", fault_id=fault.fault_id, mode=fault.mode.value, path=path)
        match fault.mode:
            case FaultMode.DELAY:
                await self._sleep(fault.delay_ms / MILLISECONDS_PER_SECOND)
                return await call_next(request)
            case FaultMode.ERROR:
                return error_response(
                    request,
                    fault.status_code,
                    code_for_status(fault.status_code),
                    f"Injected fault {fault.fault_id}: simulated upstream failure.",
                )
            case FaultMode.TIMEOUT:
                hold_ms = fault.delay_ms or DEFAULT_TIMEOUT_HOLD_MS
                await self._sleep(hold_ms / MILLISECONDS_PER_SECOND)
                return error_response(
                    request,
                    HTTPStatus.GATEWAY_TIMEOUT,
                    code_for_status(HTTPStatus.GATEWAY_TIMEOUT),
                    f"Injected fault {fault.fault_id}: simulated upstream timeout.",
                )
