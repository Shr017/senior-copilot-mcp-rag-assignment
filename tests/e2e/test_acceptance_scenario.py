"""End-to-end acceptance test of the assignment's mandatory scenario.

One request travels through the whole system: backend HTTP interface, planner,
MCP client, three real MCP servers, the Alarm API simulator, the maintenance
database, document retrieval over the real corpus, evidence reconciliation
and synthesis. Each numbered requirement of the acceptance scenario has its
own assertion block.
"""

import pytest
from fastapi.testclient import TestClient

from support.runs import Run, chat

pytestmark = pytest.mark.e2e

ACCEPTANCE_REQUEST = (
    "Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the last 90 days, "
    "identify likely contributing factors, retrieve the relevant operating procedure, and "
    "provide recommended actions with source evidence."
)
ALARM_SERVER = "alarm-management"
MAINTENANCE_SERVER = "maintenance-workorders"


@pytest.fixture
def run(client: TestClient) -> Run:
    return chat(client, ACCEPTANCE_REQUEST)


def test_run_completes_and_streams_its_progress(run: Run) -> None:
    types = run.types()

    assert types[:2] == ["run_started", "plan_created"]
    assert types[-3:] == ["evidence_ready", "answer_completed", "run_completed"]
    assert types.count("step_started") == 9
    assert types.count("step_completed") == 9
    assert run.status == "completed"
    assert [event["sequence"] for event in run.events] == list(range(1, len(types) + 1))


def test_1_asset_is_resolved_through_an_mcp_tool(run: Run) -> None:
    step = run.steps["asset"]

    assert (step["server"], step["tool"]) == (ALARM_SERVER, "search_assets")
    assert step["status"] == "completed"
    assert step["arguments"] == {"query": "Boiler Feed Pump 101", "limit": 5}
    resolved = step["output"]["results"][0]
    assert resolved["asset_id"] == "AST-1001"
    assert resolved["tag"] == "BFP-101"


def test_2_alarm_api_calls_are_chained_through_mcp(run: Run) -> None:
    steps = run.steps

    for name in ("metadata", "summary", "trend", "correlation", "latest", "recommendations"):
        assert steps[name]["server"] == ALARM_SERVER
        assert steps[name]["status"] == "completed"
    assert steps["metadata"]["arguments"] == {"asset_id": "AST-1001"}
    assert steps["summary"]["arguments"]["asset_ids"] == ["AST-1001"]
    assert steps["summary"]["arguments"]["severity"] == ["high", "critical"]
    assert steps["summary"]["arguments"]["time_range"] == {
        "start_time": "2026-04-02T00:00:00Z",
        "end_time": "2026-07-01T00:00:00Z",
    }
    latest_alarm = steps["latest"]["output"]["alarms"][0]["alarm_id"]
    assert steps["recommendations"]["arguments"]["alarm_id"] == latest_alarm
    assert steps["recommendations"]["depends_on"] == ["latest"]


def test_2b_the_chain_crosses_to_a_second_mcp_server(run: Run) -> None:
    step = run.steps["maintenance"]

    assert (step["server"], step["tool"]) == (MAINTENANCE_SERVER, "get_maintenance_history")
    assert step["arguments"] == {"asset_tag": "BFP-101"}
    assert step["output"]["summary"]["overdue_preventive_tasks"] == 1


def test_3_documents_are_retrieved_with_a_query_built_from_alarm_data(run: Run) -> None:
    step = run.steps["documents"]
    evidence = run.evidence

    assert step["kind"] == "retrieval"
    assert step["depends_on"] == ["asset", "summary"]
    assert step["arguments"]["used_fallback_query"] is False
    assert step["arguments"]["query"].startswith("pump Low Suction Pressure")
    assert step["arguments"]["filters"]["asset_tags"] == "BFP-101"
    assert evidence["retrieval_confidence"] == "high"
    retrieved = {(doc["doc_id"], doc["revision"]) for doc in evidence["documents"]}
    assert ("SOP-BFP-001", "C") in retrieved
    assert ("TSG-PUMP-002", "B") in retrieved
    procedure = next(
        doc
        for doc in evidence["documents"]
        if doc["doc_id"] == "SOP-BFP-001" and doc["section_path"][-1] == "4.2 Low Suction Pressure"
    )
    assert procedure["source_file"] == "sop-bfp-001-rev-c.md"
    assert procedure["start_line"] < procedure["end_line"]
    assert 'section "4.2 Low Suction Pressure"' in procedure["citation"]


def test_4_the_answer_combines_alarm_maintenance_and_document_evidence(run: Run) -> None:
    answer = run.answer
    findings = " ".join(item["text"] for item in answer["findings"])
    factors = " ".join(item["text"] for item in answer["contributing_factors"])
    actions = " ".join(item["text"] for item in answer["recommended_actions"])

    assert "44 high and critical alarms were raised between 2026-04-02 and 2026-07-01" in findings
    assert "Low Suction Pressure (22)" in findings
    assert "alarm count is increasing" in findings
    assert "Low Suction Pressure on Boiler Feed Pump 101 was followed by High Vibration" in factors
    assert "'Suction strainer cleaning' is 81 days overdue" in factors
    assert "cavitation signature" in factors
    assert "Suction strainer fouling" in factors
    assert "SOP-BFP-001 rev C, 4.2 Low Suction Pressure:" in actions
    assert "change over to BFP-102" in actions
    assert "Raise a work order to clean the suction strainer." in actions
    assert answer["confidence"] == "high"
    assert answer["gaps"] == []


def test_5_every_statement_is_cited_and_every_citation_exists(run: Run) -> None:
    statements = run.statements()
    cited = run.cited()

    assert all(statement["supported"] for statement in statements)
    assert all(statement["citations"] for statement in statements)
    assert cited <= run.evidence_ids()
    assert any(citation.startswith("T") for citation in cited)
    assert any(citation.startswith("D") for citation in cited)
    document_actions = [
        action
        for action in run.answer["recommended_actions"]
        if action["citations"][0].startswith("D")
    ]
    tool_actions = [
        action
        for action in run.answer["recommended_actions"]
        if action["citations"][0].startswith("T")
    ]
    assert document_actions
    assert tool_actions


def test_5b_the_answer_explains_how_documents_influenced_the_recommendation(run: Run) -> None:
    influence = run.answer["evidence_influence"]

    assert influence
    procedure = next(item for item in influence if "SOP-BFP-001 rev C" in item["text"])
    assert "Low Suction Pressure" in procedure["text"]
    assert procedure["citations"][0].startswith("D")
    assert any(citation.startswith("T") for citation in procedure["citations"])


def test_5c_a_superseded_revision_is_reported_and_not_acted_on(run: Run) -> None:
    superseded = [doc for doc in run.evidence["documents"] if doc["status"] == "superseded"]
    conflicts = run.answer["conflicts"]

    assert [(doc["doc_id"], doc["revision"]) for doc in superseded] == [("SOP-BFP-001", "B")]
    assert len(conflicts) == 1
    assert "Revision C is authoritative" in conflicts[0]["text"]
    assert superseded[0]["id"] in conflicts[0]["citations"]
    assert all(
        superseded[0]["id"] not in action["citations"]
        for action in run.answer["recommended_actions"]
    )


def test_7_the_execution_trace_identifies_server_tool_and_trace_for_each_step(run: Run) -> None:
    steps = run.steps

    assert len(steps) == 9
    for step in steps.values():
        assert step["trace_id"] == run.trace_id
        assert step["attempts"] == 1
        assert step["duration_ms"] >= 0
        assert step["started_at"] <= step["finished_at"]
    tool_steps = [step for step in steps.values() if step["kind"] == "tool"]
    assert {step["server"] for step in tool_steps} == {ALARM_SERVER, MAINTENANCE_SERVER}
    assert [step["evidence_id"] for step in tool_steps] == [f"T{n}" for n in range(1, 9)]
    assert all(
        step["upstream_status"] == 200 for step in tool_steps if step["server"] == ALARM_SERVER
    )
    tool_evidence = run.evidence["tools"]
    assert {item["trace_id"] for item in tool_evidence} == {run.trace_id}


def test_the_run_is_stored_and_can_be_read_back(client: TestClient) -> None:
    run = chat(client, ACCEPTANCE_REQUEST)

    stored = client.get(f"/api/runs/{run.run_id}")
    conversation = client.get(f"/api/conversations/{run.conversation_id}")

    assert stored.status_code == 200
    record = stored.json()
    assert record["status"] == "completed"
    assert record["message"] == ACCEPTANCE_REQUEST
    assert record["answer"] == run.answer
    assert len(record["steps"]) == 9
    assert record["memory"]["asset"]["tag"] == "BFP-101"
    assert [item["run_id"] for item in conversation.json()["runs"]] == [run.run_id]


def test_follow_up_shows_which_server_and_tool_handled_each_step(client: TestClient) -> None:
    first = chat(client, ACCEPTANCE_REQUEST)

    follow_up = chat(
        client, "Show which MCP server and tool handled each step", first.conversation_id
    )

    assert follow_up.plan["planner"] == "memory"
    assert follow_up.types().count("step_started") == 0
    summary = follow_up.answer["summary"]["text"]
    assert "ran 9 step(s)" in summary
    assert "2 MCP server(s) (alarm-management, maintenance-workorders)" in summary
    assert first.trace_id in summary
    findings = [item["text"] for item in follow_up.answer["findings"]]
    assert any("alarm-management.search_assets completed" in text for text in findings)
    assert any(
        "maintenance-workorders.get_maintenance_history completed" in text for text in findings
    )
    assert any("Document retrieval completed" in text for text in findings)


def test_follow_up_explains_how_the_documents_influenced_the_recommendation(
    client: TestClient,
) -> None:
    first = chat(client, ACCEPTANCE_REQUEST)

    follow_up = chat(
        client,
        "Explain how the document evidence influenced the final recommendation",
        first.conversation_id,
    )

    answer = follow_up.answer
    assert "document passage(s) retrieved" in answer["summary"]["text"]
    assert answer["evidence_influence"] == first.answer["evidence_influence"]
    assert answer["recommended_actions"]
    assert all(action["citations"][0].startswith("D") for action in answer["recommended_actions"])
    assert follow_up.evidence == first.evidence


def test_follow_up_without_an_asset_continues_with_the_same_asset(client: TestClient) -> None:
    first = chat(client, ACCEPTANCE_REQUEST)

    follow_up = chat(client, "Now investigate only the last 14 days", first.conversation_id)

    assert follow_up.steps["asset"]["arguments"]["query"] == "BFP-101"
    assert follow_up.steps["summary"]["arguments"]["time_range"]["start_time"] == (
        "2026-06-17T00:00:00Z"
    )
    assert any("asset of the previous turn" in note for note in follow_up.plan["assumptions"])
