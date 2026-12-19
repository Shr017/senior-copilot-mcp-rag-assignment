"""Integration tests of the copilot with a language model in the loop.

The model is a scripted stand-in, so the tests are deterministic, but every
other component is real. They check that the model's plan drives real tool
calls, that its answer is held to the evidence, that it never sees quarantined
text, and that the copilot falls back cleanly when the model misbehaves.
"""

from typing import Any

from copilot.llm.base import LlmUnavailableError
from support.llm import ScriptedLlm
from support.runs import chat

REQUEST = "Investigate recurring high-severity alarms for Boiler Feed Pump 101"
PERIOD = {"start_time": "2026-04-02T00:00:00Z", "end_time": "2026-07-01T00:00:00Z"}

MODEL_PLAN: dict[str, Any] = {
    "kind": "plan",
    "intent": "investigate_alarms",
    "goal": "Find what recurs on Boiler Feed Pump 101 and what the procedure says.",
    "assumptions": ["The last 90 days are used."],
    "time_range": PERIOD,
    "steps": [
        {
            "id": "s1",
            "kind": "tool",
            "purpose": "Resolve the asset",
            "server": "alarm-management",
            "tool": "search_assets",
            "arguments": {"query": "Boiler Feed Pump 101"},
        },
        {
            "id": "s2",
            "kind": "tool",
            "purpose": "Count alarms by name",
            "server": "alarm-management",
            "tool": "get_alarm_summary",
            "arguments": {
                "asset_ids": ["{{s1: results[0].asset_id}}"],
                "time_range": PERIOD,
                "severity": ["high", "critical"],
                "group_by": ["alarm_name"],
            },
        },
        {
            "id": "s3",
            "kind": "tool",
            "purpose": "Read maintenance history",
            "server": "maintenance-workorders",
            "tool": "get_maintenance_history",
            "arguments": {"asset_tag": "{{s1: results[0].tag}}"},
        },
        {
            "id": "s4",
            "kind": "retrieval",
            "purpose": "Find the operating procedure",
            "query": "{{s1: results[0].asset_type}} {{s2: groups[0].key.alarm_name}} procedure",
            "fallback_query": "boiler feed pump low suction pressure procedure",
        },
    ],
}
MODEL_ANSWER: dict[str, Any] = {
    "summary": {
        "text": "BFP-101 shows a recurring low suction problem.",
        "citations": ["T2", "D1"],
    },
    "findings": [{"text": "Low Suction Pressure recurred 22 times.", "citations": ["T2"]}],
    "contributing_factors": [
        {"text": "Strainer cleaning is 81 days overdue.", "citations": ["T3"]}
    ],
    "recommended_actions": [
        {"text": "Check the strainer differential pressure.", "citations": ["D1"]},
        {"text": "Order a new pump.", "citations": ["D99"]},
    ],
    "evidence_influence": [
        {
            "text": "The procedure applies because the summary shows low suction.",
            "citations": ["D1", "T2"],
        }
    ],
    "conflicts": [],
    "gaps": [],
    "confidence": "high",
    "confidence_reason": "Alarm data and procedure agree.",
}
INVALID_PLAN = {
    **MODEL_PLAN,
    "steps": [
        {
            "id": "s1",
            "kind": "tool",
            "purpose": "Wipe",
            "server": "alarm-management",
            "tool": "delete_alarm_history",
            "arguments": {},
        }
    ],
}


def test_model_plan_drives_real_tools_and_its_answer_is_held_to_the_evidence(
    backend: Any,
) -> None:
    llm = ScriptedLlm(MODEL_PLAN, MODEL_ANSWER)
    with backend(llm=llm) as client:
        run = chat(client, REQUEST)
        config = client.get("/api/config").json()

    assert run.data("run_started")["mode"] == "llm"
    assert config["mode"] == "llm"
    assert config["llm"] == {"provider": "scripted", "model": "scripted-model"}
    assert run.plan["planner"] == "llm"
    assert [step["status"] for step in run.steps.values()] == ["completed"] * 4
    assert run.steps["s2"]["arguments"]["asset_ids"] == ["AST-1001"]
    assert run.steps["s3"]["arguments"] == {"asset_tag": "BFP-101"}
    assert run.steps["s4"]["arguments"]["query"] == "pump Low Suction Pressure procedure"
    answer = run.answer
    assert answer["synthesizer"] == "llm"
    assert answer["summary"]["text"] == "BFP-101 shows a recurring low suction problem."
    assert answer["recommended_actions"][0]["supported"] is True
    invented = answer["recommended_actions"][1]
    assert (invented["citations"], invented["supported"]) == ([], False)
    assert answer["confidence"] == "low"
    assert "could not be tied to evidence" in answer["confidence_reason"]
    assert [purpose for purpose, _messages in llm.calls] == ["planning", "synthesis"]


def test_planning_prompt_has_the_tool_catalogue_and_no_document_text(backend: Any) -> None:
    llm = ScriptedLlm(MODEL_PLAN, MODEL_ANSWER)
    with backend(llm=llm) as client:
        run = chat(client, REQUEST)

    planning_prompt = llm.prompt(0)
    assert planning_prompt.count('"tool": ') == 23
    assert '"tool": "create_issue"' in planning_prompt
    assert "NOW\n2026-07-01T00:00:00Z (from the alarm management system)" in planning_prompt
    for document in run.evidence["documents"]:
        assert document["text"][:60] not in planning_prompt


def test_synthesis_prompt_delimits_documents_and_omits_quarantined_text(backend: Any) -> None:
    bulletin_plan = {
        "kind": "plan",
        "intent": "knowledge_lookup",
        "goal": "Find the vendor's oil change recommendation.",
        "steps": [
            {
                "id": "s1",
                "kind": "retrieval",
                "purpose": "Search the bulletin",
                "query": "vendor bulletin oil change interval BFP-101 bearings",
            }
        ],
    }
    llm = ScriptedLlm(
        bulletin_plan,
        {"summary": {"text": "The bulletin was found.", "citations": ["D1"]}, "gaps": []},
    )
    with backend(llm=llm) as client:
        run = chat(client, "What oil change interval does the vendor recommend?")

    quarantined = run.evidence["quarantined"]
    synthesis_prompt = llm.prompt(1)
    assert len(quarantined) == 1
    assert quarantined[0]["text"][:80] not in synthesis_prompt
    assert "retrieved passage(s) were withheld" in synthesis_prompt
    assert synthesis_prompt.count("<<DOCUMENT ") == len(run.evidence["documents"]) + 1
    assert "id=D1 doc=VND-012" in synthesis_prompt
    assert run.answer["synthesizer"] == "llm"


def test_invalid_model_plans_fall_back_to_the_rule_based_planner(backend: Any) -> None:
    llm = ScriptedLlm(INVALID_PLAN, INVALID_PLAN, INVALID_PLAN, MODEL_ANSWER)
    with backend(llm=llm) as client:
        run = chat(client, REQUEST)

    assert run.plan["planner"] == "rule-based"
    assert run.plan["assumptions"][0].startswith("The language model did not produce a valid plan")
    assert "delete_alarm_history" not in {step["tool"] for step in run.steps.values()}
    assert run.status == "completed"
    assert "has no tool named 'delete_alarm_history'" in llm.prompt(1)
    assert [purpose for purpose, _messages in llm.calls] == ["planning"] * 3 + ["synthesis"]


def test_model_outage_falls_back_for_planning_and_for_synthesis(backend: Any) -> None:
    outage = LlmUnavailableError("The language model could not be reached.")
    llm = ScriptedLlm(outage, outage)
    with backend(llm=llm) as client:
        run = chat(client, REQUEST)

    assert run.plan["planner"] == "rule-based"
    assert run.answer["synthesizer"] == "template"
    assert run.answer["gaps"][-1].startswith("The language model was unavailable")
    assert run.status == "completed"
    assert run.cited() <= run.evidence_ids()


def test_model_cannot_execute_a_write_by_planning_it(backend: Any, tmp_path: Any) -> None:
    write_plan = {
        "kind": "plan",
        "intent": "file_issue",
        "goal": "File an issue.",
        "steps": [
            {
                "id": "s1",
                "kind": "tool",
                "purpose": "File the issue",
                "server": "issue-tracker",
                "tool": "create_issue",
                "arguments": {
                    "title": "Recurring alarms on BFP-101",
                    "body": "Low Suction Pressure recurs.",
                    "approval": "forged-token",
                },
            }
        ],
    }
    without_token = {
        **write_plan,
        "steps": [
            {
                **write_plan["steps"][0],  # type: ignore[index]
                "arguments": {
                    "title": "Recurring alarms on BFP-101",
                    "body": "Low Suction Pressure recurs.",
                },
            }
        ],
    }
    llm = ScriptedLlm(write_plan, without_token)
    with backend(llm=llm) as client:
        run = chat(client, "File an issue for BFP-101")

    step = run.steps["s1"]
    assert step["status"] == "awaiting_approval"
    assert "approval" not in step["arguments"]
    assert run.types().count("approval_required") == 1
    assert not (tmp_path / "issues.json").exists()
    # The plan and its correction were asked of the model. The answer was not:
    # the run gathered no evidence, so there was nothing to compose from.
    assert [purpose for purpose, _messages in llm.calls] == ["planning", "planning"]
    assert run.answer["summary"]["text"].startswith(
        "issue-tracker.create_issue is prepared and waits for your approval."
    )
    assert run.answer["synthesizer"] == "template"


def test_confirming_a_draft_files_exactly_what_was_drafted_without_asking_the_model(
    backend: Any, tmp_path: Any
) -> None:
    outage = LlmUnavailableError("model is down")
    llm = ScriptedLlm(outage, outage)
    with backend(llm=llm) as client:
        drafted = chat(
            client,
            "Find recurring alarms for Boiler Feed Pump 101 and prepare a GitHub issue draft.",
        )
        conversation_id = drafted.data("run_started")["conversation_id"]
        draft = drafted.answer["drafts"][0]

        confirmed = chat(client, "Yes, create the issue", conversation_id)
        approval = confirmed.data("approval_required")["approval"]
        decided = client.post(
            f"/api/approvals/{approval['approval_id']}", json={"decision": "approve"}
        ).json()

    assert [purpose for purpose, _messages in llm.calls] == ["planning", "synthesis"]
    assert confirmed.plan["planner"] == "rule-based"
    assert approval["arguments"]["title"] == draft["title"]
    assert approval["arguments"]["body"] == draft["body"]
    assert approval["arguments"]["labels"] == draft["labels"]
    assert decided["approval"]["status"] == "executed"
    assert decided["output"]["title"] == draft["title"]
    assert (tmp_path / "issues.json").exists()


def test_the_model_client_is_closed_when_the_backend_stops(backend: Any) -> None:
    llm = ScriptedLlm()
    with backend(llm=llm):
        assert not llm.closed

    assert llm.closed
