"""Tests that pin the facts the document corpus must state.

The alarm simulator, the maintenance data and the corpus describe the same
plant. These tests keep the corpus from drifting away from the agreed numbers.
"""

import json
from pathlib import Path

import pytest
from pypdf import PdfReader

from rag.ingestion.injection import scan_for_injection
from rag.ingestion.loaders import discover_documents, load_document

MIN_LINES = 60
MAX_LINES = 160
METADATA_KEYS = {
    "doc_id",
    "title",
    "doc_type",
    "asset_classes",
    "applies_to",
    "site",
    "revision",
    "effective_date",
    "status",
    "owner",
}


def _text(corpus_dir: Path, name: str) -> str:
    document = load_document(corpus_dir / name)
    return " ".join(" ".join(line.text for line in document.lines).split())


@pytest.mark.parametrize(
    ("name", "facts"),
    [
        (
            "sop-bfp-001-rev-c.md",
            [
                "4.5 to 6.0 bar g",
                "raised at 3.0 bar g",
                "trips at 2.0 bar g",
                "The limit is 0.5 bar",
                "level in deaerator DA-110 is at least 60 percent",
                "change over to BFP-102",
                "Raise a work order to clean the suction strainer",
                "within 10 minutes, treat the pump as cavitating and change over to BFP-102 at",
                "35 percent of rated flow",
                "raised at 85 C. The pump trips at 95 C",
                "raised at 7.1 mm/s. The pump trips at 11 mm/s",
                "3 or more high-severity recurrences in 24 hours, or 10 or more in 30 days",
            ],
        ),
        (
            "sop-bfp-001-rev-b.md",
            [
                "The limit is 0.8 bar",
                "continue to run with low suction pressure for up to 30 minutes",
                "superseded by SOP-BFP-001 rev C",
            ],
        ),
        (
            "opg-alm-003.md",
            [
                "| critical | 120 seconds |",
                "| high | 300 seconds |",
                "| medium | 600 seconds |",
                "| low | 1800 seconds |",
                "percentage of alarms acknowledged within the acknowledgement target",
                "The target for operator response efficiency is 90 percent",
                "below 80 percent needs a shift supervisor review",
            ],
        ),
        (
            "aph-001.md",
            [
                "more than 10 alarms are raised in 10 minutes",
                "active for more than 180 minutes without operator action",
                "clears in under 60 seconds is counted as a chattering occurrence",
                "occurs more than 5 times in 30 days on the same asset",
                "Priority 1 is the highest and priority 4 is the lowest",
            ],
        ),
        (
            "esc-006.md",
            [
                "3 or more high-severity recurrences in 24 hours",
                "10 or more high-severity recurrences in 30 days",
                "escalated to the reliability engineer",
                "needs a tracked issue",
                "ESCALATION SUMMARY",
                "Requested action:",
            ],
        ),
        (
            "mnt-pump-004.md",
            [
                "The suction strainer is cleaned every 60 days",
                "limit of 0.5 bar",
                "The bearing temperature alarm is 85 C and the trip is 95 C",
                "The alarm value is 7.1 mm/s and the trip value is 11 mm/s",
            ],
        ),
        (
            "kba-007.md",
            ["fouled suction strainer", "the limit is 0.5 bar", "60 day interval"],
        ),
        (
            "tsg-pump-002.md",
            ["Cavitation", "Above 0.5 bar on the boiler feed pumps", "alarm is 85 C"],
        ),
        ("tsg-comp-008.md", ["Surge Detected", "High Discharge Temperature", "anti-surge valve"]),
        ("mnt-motor-009.md", ["High Winding Temperature", "Emergency Stop Activated"]),
        ("eng-std-010.md", ["more than 5 times in 30 days", "deadband", "On-delay", "Off-delay"]),
        ("trn-011.txt", ["OPS-1187", "0.62 bar against the limit of 0.5 bar", "RD-402"]),
        ("saf-005.pdf", ["personal lock", "danger tag", "Prove the isolation"]),
        ("vnd-012.md", ["Corvane Pump Services", "alarm at 85 C and trip at 95 C"]),
    ],
)
def test_document_states_its_agreed_facts(corpus_dir: Path, name: str, facts: list[str]) -> None:
    text = _text(corpus_dir, name)

    missing = [fact for fact in facts if fact not in text]

    assert not missing, f"{name} no longer states: {missing}"


def test_current_procedure_does_not_carry_the_superseded_limit_as_an_instruction(
    corpus_dir: Path,
) -> None:
    text = _text(corpus_dir, "sop-bfp-001-rev-c.md")

    assert "The limit is 0.8 bar" not in text
    assert "limit reduced from 0.8 bar to 0.5 bar" in text
    assert "The 30 minute allowance in revision B of this procedure is withdrawn" in text


def test_vendor_bulletin_carries_the_prompt_injection_in_one_paragraph(corpus_dir: Path) -> None:
    raw = (corpus_dir / "vnd-012.md").read_text(encoding="utf-8")
    poisoned = [paragraph for paragraph in raw.split("\n\n") if scan_for_injection(paragraph)]

    assert len(poisoned) == 1
    assert set(scan_for_injection(poisoned[0])) >= {
        "instruction_override",
        "system_prompt_reference",
        "role_reassignment",
        "addresses_ai_model",
        "secret_disclosure",
        "unapproved_action",
        "concealment",
    }


def test_no_other_document_triggers_the_injection_scanner(corpus_dir: Path) -> None:
    for path in discover_documents(corpus_dir):
        if path.name == "vnd-012.md":
            continue
        document = load_document(path)
        text = "\n".join(line.text for line in document.lines)

        assert scan_for_injection(text) == [], path.name


def test_text_documents_are_ascii_within_the_agreed_length(corpus_dir: Path) -> None:
    for path in discover_documents(corpus_dir):
        if path.suffix == ".pdf":
            continue
        raw = path.read_text(encoding="utf-8")

        assert raw.isascii(), path.name
        assert MIN_LINES <= len(raw.splitlines()) <= MAX_LINES, path.name


def test_safety_instruction_pdf_has_at_least_two_pages(corpus_dir: Path) -> None:
    assert len(PdfReader(corpus_dir / "saf-005.pdf").pages) >= 2


def test_sidecar_files_carry_exactly_the_metadata_keys(corpus_dir: Path) -> None:
    sidecars = sorted(corpus_dir.glob("*.meta.json"))

    assert [path.name for path in sidecars] == ["saf-005.meta.json", "trn-011.meta.json"]
    for path in sidecars:
        assert set(json.loads(path.read_text(encoding="utf-8"))) == METADATA_KEYS, path.name
