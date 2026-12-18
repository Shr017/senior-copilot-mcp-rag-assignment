"""A sink that collects run events for inspection in tests."""

from typing import Any

from copilot.domain.events import EventType


class EventLog:
    """Collects the events a run publishes, in order."""

    def __init__(self) -> None:
        self.events: list[tuple[EventType, dict[str, Any]]] = []

    async def __call__(self, event_type: EventType, data: dict[str, Any]) -> None:
        """Record one event."""
        self.events.append((event_type, data))

    def types(self) -> list[str]:
        """Return the event types in the order they were published."""
        return [event_type for event_type, _data in self.events]

    def of(self, event_type: str) -> list[dict[str, Any]]:
        """Return the payloads of every event of one type."""
        return [data for kind, data in self.events if kind == event_type]
