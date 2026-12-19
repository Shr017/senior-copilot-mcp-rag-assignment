"""Tests for the orchestrator: a whole turn, from request to stored run."""

import sqlite3
from typing import Any

import pytest

from copilot.domain.answer import Answer
from copilot.domain.events import RunEvent
from copilot.domain.plan import Plan, PlanStep
from copilot.evidence.reconciler import EvidenceReconciler
from copilot.execution.executor import PlanExecutor
from copilot.orchestrator import CopilotOrchestrator
from copilot.planning.base import Clarification, PlanningContext, PlanningOutcome, Recall
from copilot.planning.validator import PlanValidator
from copilot.registry.registry import ToolRegistry
from copilot.store.sqlite_store import CopilotStore
from copilot.synthesis.base import SynthesisRequest, Synthesizer
from copilot.synthesis.template import TemplateSynthesizer
from support.toy import PLANT, RECORDS, Script, ScriptedRetriever

CONVERSATION = "conv-orchestrator"


class QueuedPlanner:
    """Returns prepared outcomes in order and records the contexts it was given."""

    def __init__(self, validator: PlanValidator, *outcomes: PlanningOutcome | Exception) -> None:
        self._validator = validator
        self._outcomes = list(outcomes)
        self.contexts: list[PlanningContext] = []

    async def plan(self, context: PlanningContext) -> PlanningOutcome:
        self.contexts.append(context)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, Plan):
            return self._validator.prepare(outcome, tolerate_unavailable_tools=True)
        return outcome


def investigation() -> Plan:
    return Plan(
        intent="investigate_alarms",
        goal="Investigate the pump",
        steps=[
            PlanStep(
                id="s1",
                kind="tool",
                purpose="Find the pump",
                server=PLANT,
                tool="find",
                arguments={"query": "pump"},
            ),
            PlanStep(
                id="s2",
                kind="tool",
                purpose="Read its alarms",
                server=PLANT,
                tool="detail",
                arguments={"item_id": "{{s1: results[0].item_id}}"},
            ),
            PlanStep(
                id="s3",
                kind="tool",
                purpose="Read its history",
                server=RECORDS,
                tool="history",
                arguments={"tag": "{{s1: results[0].tag}}"},
            ),
            PlanStep(
                id="s4",
                kind="retrieval",
                purpose="Find the procedure",
                query="{{s2: alarm_names}} procedure",
                fallback_query="pump procedure",
            ),
        ],
    )


class Harness:
    """An orchestrator over the toy servers, with its collected events."""

    def __init__(
        self,
        registry: ToolRegistry,
        executor: PlanExecutor,
        store: CopilotStore,
        planner: QueuedPlanner,
        synthesizer: Synthesizer | None = None,
    ) -> None:
        self.events: list[RunEvent] = []
        self.planner = planner
        self.store = store
        self.orchestrator = CopilotOrchestrator(
            registry=registry,
            planner=planner,
            executor=executor,
            reconciler=EvidenceReconciler(),
            synthesizer=synthesizer or TemplateSynthesizer(),
            store=store,
            mode="offline",
            discovery_max_age_seconds=3600,
        )

    async def turn(self, message: str) -> Any:
        async def collect(event: RunEvent) -> None:
            self.events.append(event)

        return await self.orchestrator.run_turn(message, CONVERSATION, collect)

    def types(self) -> list[str]:
        return [event.type for event in self.events]

    def data(self, event_type: str) -> dict[str, Any]:
        return next(event.data for event in self.events if event.type == event_type)


@pytest.fixture
def make_harness(
    toy_registry: ToolRegistry,
    executor: PlanExecutor,
    store: CopilotStore,
    toy_validator: PlanValidator,
) -> Any:
    def build(
        *outcomes: PlanningOutcome | Exception, synthesizer: Synthesizer | None = None
    ) -> Harness:
        planner = QueuedPlanner(toy_validator, *outcomes)
        return Harness(toy_registry, executor, store, planner, synthesizer)

    return build


@pytest.mark.anyio
async def test_every_tool_call_of_a_run_is_tagged_with_the_run_identifier(
    make_harness: Any, toy_registry: ToolRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    tags: list[str | None] = []
    call_tool = toy_registry.call_tool

    async def recording(server: str, tool: str, arguments: Any, trace: Any, **options: Any) -> Any:
        tags.append(trace.metadata_tag)
        return await call_tool(server, tool, arguments, trace, **options)

    monkeypatch.setattr(toy_registry, "call_tool", recording)
    harness = make_harness(investigation())

    record = await harness.turn("Investigate the pump")

    assert len(tags) >= 3
    assert set(tags) == {record.run_id}


@pytest.mark.anyio
async def test_turn_publishes_ordered_events_and_stores_the_run(make_harness: Any) -> None:
    harness = make_harness(investigation())

    record = await harness.turn("Investigate the pump")

    types = harness.types()
    assert types[0] == "run_started"
    assert types[1] == "plan_created"
    assert types[-3:] == ["evidence_ready", "answer_completed", "run_completed"]
    assert types.count("step_completed") == 4
    assert [event.sequence for event in harness.events] == list(range(1, len(types) + 1))
    assert {event.run_id for event in harness.events} == {record.run_id}
    started = harness.data("run_started")
    assert started["conversation_id"] == CONVERSATION
    assert started["mode"] == "offline"
    assert started["trace_id"] == record.trace_id
    assert record.status == "completed"
    assert record.duration_ms > 0
    assert record.plan is not None
    assert [step.status for step in record.steps] == ["completed"] * 4
    assert [step.evidence_id for step in record.steps] == ["T1", "T2", "T3", None]
    assert {step.trace_id for step in record.steps} == {record.trace_id}
    assert await harness.store.get_run(record.run_id) == record


@pytest.mark.anyio
async def test_answer_cites_tool_and_document_evidence_from_the_same_run(
    make_harness: Any,
) -> None:
    harness = make_harness(investigation())

    record = await harness.turn("Investigate the pump")

    assert record.answer is not None
    assert [item.id for item in record.evidence.tools] == ["T1", "T2", "T3"]
    assert [item.id for item in record.evidence.documents] == ["D1"]
    assert record.evidence.retrieval_query == "Low Suction Pressure, High Vibration procedure"
    cited = {
        citation for statement in record.answer.statements() for citation in statement.citations
    }
    assert "D1" in cited
    assert cited <= record.evidence.identifiers()
    published = harness.data("answer_completed")
    assert published["answer"]["synthesizer"] == "template"
    assert len(published["steps"]) == 4


@pytest.mark.anyio
async def test_failing_source_gives_a_partial_run_with_the_gap_stated(
    make_harness: Any, script: Script, retriever: ScriptedRetriever
) -> None:
    script.history_available = False
    script.missing_items = {"A-1"}
    harness = make_harness(investigation())

    record = await harness.turn("Investigate the pump")

    assert record.status == "partial"
    assert [step.status for step in record.steps] == ["completed", "failed", "failed", "completed"]
    assert retriever.requests[0].query == "pump procedure"
    assert record.answer is not None
    assert any("plant.detail failed (NOT_FOUND)" in gap for gap in record.answer.gaps)
    assert any("records.history failed (UPSTREAM_ERROR)" in gap for gap in record.answer.gaps)
    assert record.answer.confidence == "medium"
    assert harness.data("run_completed")["status"] == "partial"


@pytest.mark.anyio
async def test_clarification_ends_the_turn_without_running_anything(
    make_harness: Any, script: Script
) -> None:
    harness = make_harness(Clarification("Which asset?", ["Investigate BFP-101"]))

    record = await harness.turn("Investigate it")

    assert harness.types() == ["run_started", "clarification_requested", "run_completed"]
    assert harness.data("clarification_requested") == {
        "question": "Which asset?",
        "suggestions": ["Investigate BFP-101"],
    }
    assert record.status == "clarification"
    assert record.answer is None
    assert script.calls == []


@pytest.mark.anyio
async def test_question_about_the_trace_is_answered_from_the_stored_run(
    make_harness: Any, script: Script
) -> None:
    harness = make_harness(investigation(), Recall("trace"))
    first = await harness.turn("Investigate the pump")
    calls_after_first_turn = len(script.calls)
    harness.events.clear()

    record = await harness.turn("Show which MCP server and tool handled each step")

    assert len(script.calls) == calls_after_first_turn
    assert record.status == "completed"
    assert record.plan is not None
    assert (record.plan.intent, record.plan.planner) == ("explain_trace", "memory")
    assert record.answer is not None
    assert "2 MCP server(s) (plant, records)" in record.answer.summary.text
    assert first.trace_id in record.answer.summary.text
    texts = [finding.text for finding in record.answer.findings]
    assert texts[0].startswith("Step 1 (s1): plant.find completed in")
    assert texts[2].startswith("Step 3 (s3): records.history completed in")
    assert texts[3].startswith("Step 4 (s4): Document retrieval completed in")
    assert record.answer.findings[0].citations == ["T1"]
    assert record.answer.findings[3].citations == ["D1"]
    assert harness.types().count("step_completed") == 4
    assert harness.data("plan_created")["replayed"] is True
    assert harness.planner.contexts[1].conversation.last_run == first


@pytest.mark.anyio
async def test_question_about_the_evidence_is_answered_from_the_stored_run(
    make_harness: Any, script: Script
) -> None:
    harness = make_harness(investigation(), Recall("evidence"))
    first = await harness.turn("Investigate the pump")
    calls_after_first_turn = len(script.calls)

    record = await harness.turn("Explain how the document evidence influenced the recommendation")

    assert len(script.calls) == calls_after_first_turn
    assert record.answer is not None
    assert "used 1 document passage(s)" in record.answer.summary.text
    assert "high confidence" in record.answer.summary.text
    assert record.answer.findings[0].citations == ["D1"]
    assert first.answer is not None
    assert record.answer.evidence_influence == first.answer.evidence_influence
    assert all(
        any(citation.startswith("D") for citation in action.citations)
        for action in record.answer.recommended_actions
    )
    assert record.evidence == first.evidence


@pytest.mark.anyio
async def test_unexpected_failure_ends_the_run_cleanly(make_harness: Any) -> None:
    harness = make_harness(RuntimeError("planner exploded with secret detail"))

    record = await harness.turn("Investigate the pump")

    assert harness.types() == ["run_started", "run_failed", "run_completed"]
    error = harness.data("run_failed")["error"]
    assert error["code"] == "INTERNAL"
    assert "RuntimeError" in error["message"]
    assert "secret detail" not in error["message"]
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "INTERNAL"
    assert record.trace_id in record.error.message
    assert await harness.store.get_run(record.run_id) == record


class BrokenSynthesizer:
    """A synthesizer that fails after the tools have run."""

    async def synthesize(self, request: SynthesisRequest) -> Answer:
        raise KeyError("alarm_name")


@pytest.mark.anyio
async def test_a_run_that_fails_late_keeps_its_plan_steps_and_evidence(make_harness: Any) -> None:
    harness = make_harness(investigation(), synthesizer=BrokenSynthesizer())

    record = await harness.turn("Investigate the pump")

    assert harness.types()[-3:] == ["evidence_ready", "run_failed", "run_completed"]
    assert harness.data("run_completed")["status"] == "failed"
    assert record.status == "failed"
    assert record.plan is not None
    assert [step.status for step in record.steps] == ["completed"] * 4
    assert [item.id for item in record.evidence.tools] == ["T1", "T2", "T3"]
    assert record.answer is None
    stored = await harness.store.get_run(record.run_id)
    assert stored == record


@pytest.mark.anyio
async def test_a_run_that_cannot_be_stored_is_still_answered(
    make_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = make_harness(investigation())

    async def refuse(_record: Any) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(harness.store, "save_run", refuse)

    record = await harness.turn("Investigate the pump")

    assert record.status == "completed"
    assert record.answer is not None
    assert harness.types()[-2:] == ["answer_completed", "run_completed"]


@pytest.mark.anyio
async def test_planner_is_given_the_catalogue_the_clock_and_the_memory(
    make_harness: Any,
) -> None:
    harness = make_harness(investigation(), Clarification("Anything else?"))
    first = await harness.turn("Investigate the pump")
    await harness.turn("And now?")

    opening, follow_up = harness.planner.contexts

    assert {tool.qualified_name for tool in opening.catalog} == {
        "plant.find",
        "plant.detail",
        "plant.flaky",
        "records.history",
        "records.write_note",
    }
    assert "copilot's own clock" in opening.now_source
    assert opening.conversation.turn_count == 0
    assert opening.conversation.last_run is None
    assert follow_up.conversation.turn_count == 1
    assert follow_up.conversation.last_run == first
    assert follow_up.conversation.memory is not None
    assert follow_up.conversation.memory.intent == "investigate_alarms"
