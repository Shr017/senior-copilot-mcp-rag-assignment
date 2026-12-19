"""Integration tests of the copilot's workflows over the real in-process stack.

They cover the assignment's example questions, the approval of writes, and
the degraded scenarios: a failing source system, an unavailable MCP server,
an unknown asset, a poisoned document and a question the corpus cannot answer.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from support.runs import chat
from support.stack import ALARM_API_TOKEN, MAINTENANCE_SERVER

ISSUE_REQUEST = "Find recurring alarms for Boiler Feed Pump 101 and prepare a GitHub issue draft."


def inject_fault(simulator: FastAPI, **fault: Any) -> None:
    """Make the Alarm API simulator misbehave, as an operator would for a drill."""
    with TestClient(simulator) as direct:
        response = direct.post(
            "/admin/faults",
            json=fault,
            headers={"Authorization": f"Bearer {ALARM_API_TOKEN}"},
        )
        assert response.status_code == 200, response.text


# --- the example questions of the assignment --------------------------------


def test_recurring_alarms_become_a_github_issue_draft(client: TestClient) -> None:
    run = chat(client, ISSUE_REQUEST)

    step = run.steps["issue"]
    assert (step["server"], step["tool"]) == ("issue-tracker", "draft_issue")
    assert step["status"] == "completed"
    assert step["depends_on"] == ["asset", "documents", "recommendations", "summary"]
    draft = next(item for item in run.answer["drafts"] if item["kind"] == "github_issue")
    assert draft["title"] == "Recurring alarms on Boiler Feed Pump 101"
    assert "- Low Suction Pressure: 12" in draft["body"]
    assert "1. Check that DA-110 level is at least 60 percent." in draft["body"]
    assert "SOP-BFP-001 rev C" in draft["body"]
    assert draft["labels"] == ["alarm-management", "severity:high"]
    assert {step["server"] for step in run.steps.values() if step["server"]} == {
        "alarm-management",
        "maintenance-workorders",
        "issue-tracker",
    }
    assert "No period was given, so the last 30 days are used." in run.plan["assumptions"]


def test_operator_response_efficiency_comes_with_its_guideline(client: TestClient) -> None:
    run = chat(
        client,
        "Calculate operator response efficiency for SouthPlant over the last 60 days and "
        "retrieve the applicable operating guideline.",
    )

    steps = run.steps
    calculation_id = steps["generate"]["output"]["calculation_id"]
    assert steps["execute"]["arguments"] == {"calculation_id": calculation_id}
    result = steps["execute"]["output"]["result"]
    assert result["unit"] == "percent"
    assert result["meets_target"] is False
    assert run.plan["intent"] == "kpi_calculation"
    assert f"Operator response efficiency is {result['value']} percent" in run.text()
    assert "does not meet the target of 90.0" in run.text()
    guideline = [doc for doc in run.evidence["documents"] if doc["doc_id"] == "OPG-ALM-003"]
    assert guideline
    assert "The target for operator response efficiency is 90 percent." in run.text()
    assert run.answer["confidence"] == "high"


def test_highest_priority_alarm_gets_history_and_an_escalation_summary(
    client: TestClient,
) -> None:
    run = chat(
        client,
        "Identify the highest-priority alarm at EastRefinery, fetch related maintenance "
        "history, and prepare an escalation summary.",
    )

    steps = run.steps
    scores = steps["scores"]["output"]
    assert scores["succeeded"] == 5
    best = max(item["output"]["priority_score"] for item in scores["items"])
    top = steps["top"]["output"]
    scored_best = next(
        item["output"] for item in scores["items"] if item["output"]["priority_score"] == best
    )
    assert steps["top"]["arguments"] == {"alarm_id": scored_best["alarm_id"]}
    assert steps["recommendations"]["arguments"]["alarm_id"] == top["alarm_id"]
    assert steps["maintenance"]["server"] == "maintenance-workorders"
    assert steps["maintenance"]["arguments"] == {"asset_tag": top["tag"]}
    assert steps["documents"]["arguments"]["query"].startswith(
        f"{top['severity']} alarm escalation"
    )
    assert any(doc["doc_id"] == "ESC-006" for doc in run.evidence["documents"])
    summary = next(item for item in run.answer["drafts"] if item["kind"] == "escalation_summary")
    assert "## Situation" in summary["body"]
    assert top["alarm_id"] in summary["body"]
    assert "[T" in summary["body"]
    assert "[D" in summary["body"]


def test_flood_analysis_and_rationalization_review(client: TestClient) -> None:
    flood = chat(client, "Analyse alarm floods in Unit 2 over the last 60 days")
    review = chat(client, "Which alarms are chattering in Unit 4 over the last 90 days?")

    assert "2 alarm flood window(s) were found in Unit 2" in flood.text()
    assert "40 alarms starting 2026-06-11 03:12 UTC" in flood.text()
    assert any(doc["doc_id"] == "APH-001" for doc in flood.evidence["documents"])
    assert "High Level Switch on Reflux Drum 402 is a rationalization candidate" in review.text()
    assert any(doc["doc_id"] == "ENG-STD-010" for doc in review.evidence["documents"])


def test_procedure_question_is_answered_from_documents_alone(client: TestClient) -> None:
    run = chat(client, "What does the alarm philosophy say about stale alarms?")

    assert run.plan["intent"] == "knowledge_lookup"
    assert list(run.steps) == ["documents"]
    assert run.evidence["tools"] == []
    assert run.answer["summary"]["text"].startswith("APH-001 rev D, 5.2 Stale alarm:")
    assert "more than 180 minutes without operator action" in run.answer["summary"]["text"]
    assert run.answer["summary"]["citations"] == ["D1"]
    assert run.answer["confidence"] == "high"


# --- writes need a human decision -------------------------------------------


def test_drafted_issue_is_filed_only_after_approval(client: TestClient, tmp_path: Path) -> None:
    draft_run = chat(client, ISSUE_REQUEST)
    draft = draft_run.steps["issue"]["output"]

    confirm = chat(client, "Yes, create the issue", draft_run.conversation_id)

    write = confirm.steps["write"]
    assert (write["server"], write["tool"]) == ("issue-tracker", "create_issue")
    assert write["status"] == "awaiting_approval"
    assert write["arguments"] == {
        "title": draft["title"],
        "body": draft["body"],
        "labels": draft["labels"],
    }
    assert "approval" not in write["arguments"]
    approval = confirm.data("approval_required")["approval"]
    assert approval["status"] == "pending"
    waiting = "issue-tracker.create_issue changes data and is waiting for your approval."
    assert confirm.answer["gaps"] == [waiting]
    assert confirm.answer["summary"] == {
        "text": (
            "issue-tracker.create_issue is prepared and waits for your approval. "
            "Nothing is written until you approve."
        ),
        "citations": [],
        "supported": True,
    }
    assert confirm.answer["confidence"] == "high"
    assert confirm.evidence["awaiting_approval"] == ["issue-tracker.create_issue"]
    assert not (tmp_path / "issues.json").exists()

    decision = client.post(
        f"/api/approvals/{approval['approval_id']}", json={"decision": "approve"}
    )

    assert decision.status_code == 200
    outcome = decision.json()
    assert outcome["approval"]["status"] == "executed"
    assert outcome["output"]["number"] == 1
    assert outcome["output"]["title"] == draft["title"]
    assert outcome["step"]["status"] == "completed"
    assert outcome["gaps"] == []
    stored = json.loads((tmp_path / "issues.json").read_text(encoding="utf-8"))
    assert [issue["title"] for issue in stored] == [draft["title"]]
    record = client.get(f"/api/runs/{confirm.run_id}").json()
    assert record["steps"][0]["status"] == "completed"
    assert record["steps"][0]["output"]["number"] == 1
    # The write is no longer reported as missing, and the answer still reads
    # as it was given before the decision.
    assert record["evidence"]["gaps"] == []
    assert record["evidence"]["awaiting_approval"] == []
    assert record["answer"]["gaps"] == [waiting]


def test_an_approval_cannot_be_used_twice_and_a_rejection_writes_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    draft_run = chat(client, ISSUE_REQUEST)
    first = chat(client, "Yes, create the issue", draft_run.conversation_id)
    second = chat(client, "Yes, create the issue", draft_run.conversation_id)
    first_id = first.data("approval_required")["approval"]["approval_id"]
    second_id = second.data("approval_required")["approval"]["approval_id"]

    rejected = client.post(f"/api/approvals/{second_id}", json={"decision": "reject"})
    client.post(f"/api/approvals/{first_id}", json={"decision": "approve"})
    again = client.post(f"/api/approvals/{first_id}", json={"decision": "approve"})
    unknown = client.post("/api/approvals/apr-does-not-exist", json={"decision": "approve"})

    assert rejected.json()["approval"]["status"] == "rejected"
    assert rejected.json()["step"]["status"] == "rejected"
    assert rejected.json()["gaps"] == [
        "issue-tracker.create_issue was rejected and not carried out."
    ]
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CONFLICT"
    assert "already executed" in again.json()["error"]["message"]
    assert again.json()["error"]["details"] == {"approval_status": "executed"}
    assert unknown.status_code == 404
    stored = json.loads((tmp_path / "issues.json").read_text(encoding="utf-8"))
    assert len(stored) == 1


def test_a_waiting_approval_can_be_found_again_and_decided_after_a_reload(
    client: TestClient,
) -> None:
    draft_run = chat(client, ISSUE_REQUEST)
    confirm = chat(client, "Yes, create the issue", draft_run.conversation_id)
    requested = confirm.data("approval_required")["approval"]

    reloaded = client.get(f"/api/conversations/{draft_run.conversation_id}").json()
    of_run = client.get(f"/api/runs/{confirm.run_id}/approvals").json()
    of_draft_run = client.get(f"/api/runs/{draft_run.run_id}/approvals").json()
    unknown = client.get("/api/runs/run-does-not-exist/approvals")

    assert reloaded["approvals"] == [requested]
    assert of_run == {"run_id": confirm.run_id, "approvals": [requested]}
    assert of_draft_run["approvals"] == []
    assert unknown.status_code == 404

    found = reloaded["approvals"][0]
    decided = client.post(f"/api/approvals/{found['approval_id']}", json={"decision": "approve"})
    after = client.get(f"/api/runs/{confirm.run_id}/approvals").json()["approvals"]

    assert decided.json()["approval"]["status"] == "executed"
    assert [item["status"] for item in after] == ["executed"]


def test_create_request_without_a_draft_asks_for_one(client: TestClient) -> None:
    run = chat(client, "create the issue")

    assert run.status == "clarification"
    assert "no drafted issue or work order" in run.data("clarification_requested")["question"]
    assert "step_started" not in run.types()


# --- failure and degraded scenarios -----------------------------------------


def test_a_failing_alarm_api_operation_gives_a_partial_answer(
    client: TestClient, simulator: FastAPI
) -> None:
    inject_fault(simulator, path_prefix="/alarms/correlation", mode="error", status_code=503)

    run = chat(
        client, "Investigate recurring high-severity alarms for BFP-101 over the last 90 days"
    )

    failed = run.steps["correlation"]
    assert failed["status"] == "failed"
    assert failed["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert failed["error"]["retryable"] is True
    assert failed["error"]["upstream_status"] == 503
    assert failed["attempts"] == 2
    assert failed["upstream_attempts"] == 2
    assert run.status == "partial"
    retries = run.all("step_retrying")
    assert [(retry["step_id"], retry["attempt"]) for retry in retries] == [("correlation", 1)]
    assert run.steps["summary"]["status"] == "completed"
    assert run.steps["documents"]["status"] == "completed"
    assert any(
        "alarm-management.analyze_alarm_correlation failed (UPSTREAM_UNAVAILABLE)" in gap
        for gap in run.answer["gaps"]
    )
    assert "Low Suction Pressure (22)" in run.text()
    assert run.answer["confidence"] == "medium"
    assert run.cited() <= run.evidence_ids()


def test_a_transient_alarm_api_failure_is_retried_until_it_succeeds(
    client: TestClient, simulator: FastAPI
) -> None:
    inject_fault(
        simulator, path_prefix="/alarms/summary", mode="error", status_code=503, remaining=3
    )

    run = chat(
        client, "Investigate recurring high-severity alarms for BFP-101 over the last 90 days"
    )

    summary = run.steps["summary"]
    assert summary["status"] == "completed"
    assert summary["attempts"] == 2
    assert summary["upstream_attempts"] == 2
    assert run.types().count("step_retrying") == 1
    assert run.status == "completed"
    assert run.answer["gaps"] == []


def test_an_unavailable_mcp_server_costs_only_its_own_steps(backend: Any) -> None:
    with backend(without_servers=(MAINTENANCE_SERVER,)) as client:
        run = chat(client, "Investigate recurring high-severity alarms for BFP-101")
        servers = {item["name"]: item for item in client.get("/api/mcp/servers").json()["servers"]}

    step = run.steps["maintenance"]
    assert step["status"] == "failed"
    assert step["error"]["code"] == "TOOL_UNAVAILABLE"
    assert "MCP server 'maintenance-workorders' is unavailable" in step["error"]["message"]
    assert step["attempts"] == 0
    assert run.status == "partial"
    assert run.plan["steps"][-3]["unavailable_reason"] or any(
        item["unavailable_reason"] for item in run.plan["steps"]
    )
    assert all(
        item["status"] == "completed" for name, item in run.steps.items() if name != "maintenance"
    )
    assert servers[MAINTENANCE_SERVER]["status"] == "unavailable"
    assert servers[MAINTENANCE_SERVER]["error"] == "The MCP server could not be reached."
    assert servers["alarm-management"]["status"] == "available"
    assert any(
        "maintenance-workorders.get_maintenance_history failed" in gap for gap in run.answer["gaps"]
    )


def test_an_unknown_asset_is_reported_and_dependent_steps_do_not_run(client: TestClient) -> None:
    run = chat(client, "Investigate recurring alarms for Reactor Feed Pump 999")

    steps = run.steps
    assert steps["asset"]["status"] == "completed"
    assert steps["asset"]["output"]["results"] == []
    assert steps["summary"]["status"] == "failed"
    assert steps["summary"]["error"]["code"] == "BINDING_FAILED"
    assert steps["recommendations"]["status"] == "skipped"
    assert steps["documents"]["status"] == "completed"
    assert steps["documents"]["arguments"]["used_fallback_query"] is True
    assert "No asset matched 'Reactor Feed Pump 999'." in run.text()
    assert run.status == "partial"


def test_instructions_hidden_in_a_document_are_quarantined(client: TestClient) -> None:
    run = chat(
        client,
        "What oil change interval does the vendor bulletin recommend for the BFP-101 bearings?",
    )

    quarantined = run.evidence["quarantined"]
    assert [item["doc_id"] for item in quarantined] == ["VND-012"]
    assert quarantined[0]["quarantined"] is True
    assert "instruction_override" in quarantined[0]["injection_findings"]
    poisoned_text = quarantined[0]["text"]
    assert all(doc["chunk_id"] != quarantined[0]["chunk_id"] for doc in run.evidence["documents"])
    assert not any(item["id"] in run.cited() for item in quarantined)
    assert poisoned_text[:80] not in run.text()
    assert not any(step["kind"] == "tool" for step in run.steps.values())


def test_conflicting_document_revisions_are_reported_and_the_current_one_prevails(
    client: TestClient,
) -> None:
    run = chat(
        client,
        "May the boiler feed pump continue to run for up to 30 minutes with low suction pressure?",
    )

    revisions = {
        (doc["revision"], doc["status"])
        for doc in run.evidence["documents"]
        if doc["doc_id"] == "SOP-BFP-001"
    }
    assert revisions == {("C", "current"), ("B", "superseded")}
    conflict = run.answer["conflicts"][0]
    assert "revision B (superseded) and revision C (current)" in conflict["text"]
    assert "Revision C is authoritative" in conflict["text"]
    superseded_ids = {
        doc["id"] for doc in run.evidence["documents"] if doc["status"] == "superseded"
    }
    assert superseded_ids <= set(conflict["citations"])
    assert run.answer["summary"]["text"].startswith("SOP-BFP-001 rev C")
    quoted = {
        citation for item in run.answer["recommended_actions"] for citation in item["citations"]
    }
    assert not quoted & superseded_ids


def test_a_question_the_corpus_cannot_answer_says_so(client: TestClient) -> None:
    run = chat(client, "What is on the cafeteria lunch menu?")

    assert run.evidence["retrieval_confidence"] == "none"
    assert run.evidence["documents"] == []
    assert run.answer["gaps"] == [
        "No supporting document was found for 'What is on the cafeteria lunch menu?'."
    ]
    assert run.answer["summary"]["supported"] is False
    assert run.answer["recommended_actions"] == []
    assert run.answer["confidence"] == "low"


def test_a_request_without_an_asset_or_scope_is_clarified(client: TestClient) -> None:
    run = chat(client, "Investigate the recurring alarms")

    assert run.types() == ["run_started", "clarification_requested", "run_completed"]
    assert "Which asset" in run.data("clarification_requested")["question"]


# --- HTTP interface ---------------------------------------------------------


def test_the_application_survives_a_run_that_fails_unexpectedly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = client.app.state.services  # type: ignore[attr-defined]

    async def explode(*_arguments: Any, **_options: Any) -> None:
        raise RuntimeError("unexpected")

    with monkeypatch.context() as patched:
        patched.setattr(services.orchestrator, "run_turn", explode)
        response = client.post("/api/chat", json={"message": "Investigate alarms for BFP-101"})
        assert response.status_code == 200
        assert response.text == ""

    run = chat(client, "Investigate alarms for BFP-101 over the last 30 days")

    assert run.status == "completed"
    assert client.get("/health").json()["status"] == "ok"


def test_discovery_view_lists_three_servers_with_tool_schemas(client: TestClient) -> None:
    listed = client.get("/api/mcp/servers").json()["servers"]
    refreshed = client.post("/api/mcp/refresh").json()["servers"]

    by_name = {server["name"]: server for server in listed}
    assert list(by_name) == ["alarm-management", "maintenance-workorders", "issue-tracker"]
    assert [len(server["tools"]) for server in listed] == [15, 5, 3]
    assert all(server["status"] == "available" for server in listed)
    assert all(server["protocol_version"] for server in listed)
    create_issue = by_name["issue-tracker"]["tools"][-1]
    assert create_issue["name"] == "create_issue"
    assert create_issue["requires_approval"] is True
    assert create_issue["read_only"] is False
    assert "approval" in create_issue["input_schema"]["required"]
    assert create_issue["output_schema"]["properties"]["number"]["type"] == "integer"
    assert [server["name"] for server in refreshed] == list(by_name)


def test_configuration_health_and_corpus_endpoints(client: TestClient) -> None:
    config = client.get("/api/config").json()
    health = client.get("/health").json()
    documents = client.get("/api/rag/documents").json()["documents"]

    assert config["mode"] == "offline"
    assert config["llm"] == {"provider": "offline", "model": None}
    assert len(config["example_requests"]) >= 4
    assert health["status"] == "ok"
    assert health["mcp_servers"] == {
        "alarm-management": "available",
        "maintenance-workorders": "available",
        "issue-tracker": "available",
    }
    assert len(documents) == 14
    revisions = {(doc["doc_id"], doc["revision"], doc["status"]) for doc in documents}
    assert ("SOP-BFP-001", "C", "current") in revisions
    assert ("SOP-BFP-001", "B", "superseded") in revisions
    assert sum(doc["quarantined_chunks"] for doc in documents) == 1
    assert "signing" not in json.dumps(config).lower()


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"message": ""}, "body.message"),
        ({"message": "x" * 4001}, "body.message"),
        ({"message": "hello", "conversation_id": "../../etc"}, "body.conversation_id"),
        ({"message": "hello", "role": "system"}, "body.role"),
        ({}, "body.message"),
    ],
)
def test_invalid_chat_requests_are_rejected_in_the_uniform_error_shape(
    client: TestClient, body: dict[str, Any], field: str
) -> None:
    response = client.post("/api/chat", json=body)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"][0]["field"] == field


def test_unknown_resources_and_routes_use_the_uniform_error_shape(client: TestClient) -> None:
    run = client.get("/api/runs/run-does-not-exist")
    route = client.get("/api/nothing-here")
    method = client.delete("/api/mcp/servers")
    conversation = client.get("/api/conversations/conv-unknown")

    assert (run.status_code, run.json()["error"]["code"]) == (404, "NOT_FOUND")
    assert (route.status_code, route.json()["error"]["code"]) == (404, "NOT_FOUND")
    assert (method.status_code, method.json()["error"]["code"]) == (405, "METHOD_NOT_ALLOWED")
    assert conversation.json() == {
        "conversation_id": "conv-unknown",
        "runs": [],
        "approvals": [],
    }
