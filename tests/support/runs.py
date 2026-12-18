"""Drive the backend's chat route and read the events of a run."""

from typing import Any

from fastapi.testclient import TestClient

from support.app import parse_events


class Run:
    """The events of one run, with the parts tests look at most."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.events = events

    def types(self) -> list[str]:
        """Return the event types in order."""
        return [event["type"] for event in self.events]

    def data(self, event_type: str) -> dict[str, Any]:
        """Return the payload of the first event of one type."""
        for event in self.events:
            if event["type"] == event_type:
                payload: dict[str, Any] = event["data"]
                return payload
        raise AssertionError(f"no {event_type} event in {self.types()}")

    def all(self, event_type: str) -> list[dict[str, Any]]:
        """Return the payloads of every event of one type."""
        return [event["data"] for event in self.events if event["type"] == event_type]

    @property
    def run_id(self) -> str:
        """Identifier of the run."""
        identifier: str = self.events[0]["run_id"]
        return identifier

    @property
    def conversation_id(self) -> str:
        """Identifier of the conversation the run belongs to."""
        identifier: str = self.data("run_started")["conversation_id"]
        return identifier

    @property
    def trace_id(self) -> str:
        """Trace identifier of the run."""
        identifier: str = self.data("run_started")["trace_id"]
        return identifier

    @property
    def status(self) -> str:
        """Final status of the run."""
        status: str = self.data("run_completed")["status"]
        return status

    @property
    def plan(self) -> dict[str, Any]:
        """The plan as published."""
        plan: dict[str, Any] = self.data("plan_created")["plan"]
        return plan

    @property
    def steps(self) -> dict[str, dict[str, Any]]:
        """The final record of each step, by step identifier."""
        final: list[dict[str, Any]] = self.data("answer_completed")["steps"]
        return {step["step_id"]: step for step in final}

    @property
    def evidence(self) -> dict[str, Any]:
        """The evidence bundle."""
        evidence: dict[str, Any] = self.data("evidence_ready")["evidence"]
        return evidence

    @property
    def answer(self) -> dict[str, Any]:
        """The answer."""
        answer: dict[str, Any] = self.data("answer_completed")["answer"]
        return answer

    def statements(self) -> list[dict[str, Any]]:
        """Return every statement of the answer."""
        answer = self.answer
        return [
            answer["summary"],
            *answer["findings"],
            *answer["contributing_factors"],
            *answer["recommended_actions"],
            *answer["evidence_influence"],
            *answer["conflicts"],
        ]

    def cited(self) -> set[str]:
        """Return every evidence identifier the answer cites."""
        return {citation for statement in self.statements() for citation in statement["citations"]}

    def evidence_ids(self) -> set[str]:
        """Return every evidence identifier that exists in the run."""
        evidence = self.evidence
        return {item["id"] for item in evidence["tools"]} | {
            item["id"] for item in evidence["documents"]
        }

    def text(self) -> str:
        """Return the whole answer as one string, for substring checks."""
        answer = self.answer
        parts = [statement["text"] for statement in self.statements()]
        parts += answer["gaps"]
        parts += [f"{draft['title']}\n{draft['body']}" for draft in answer["drafts"]]
        return "\n".join(parts)


def chat(client: TestClient, message: str, conversation_id: str | None = None) -> Run:
    """Send a message and return the completed run."""
    body: dict[str, Any] = {"message": message}
    if conversation_id is not None:
        body["conversation_id"] = conversation_id
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return Run(parse_events(response.text))
