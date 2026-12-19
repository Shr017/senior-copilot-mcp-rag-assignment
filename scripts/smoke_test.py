"""Run the acceptance scenario against a running backend and check the result.

    python scripts/smoke_test.py [BASE_URL]

Used after `docker compose up` and in CI to confirm that the composed system
works end to end: MCP discovery, cross-server tool chaining, document
retrieval, and an answer whose citations all exist. Exits non-zero on the
first failed check. Standard library only, so it runs anywhere Python does.
"""

import json
import sys
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "http://127.0.0.1:8080"
REQUEST_TIMEOUT_SECONDS = 180
ACCEPTANCE_REQUEST = (
    "Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the last 90 days, "
    "identify likely contributing factors, retrieve the relevant operating procedure, and "
    "provide recommended actions with source evidence."
)
EXPECTED_SERVERS = {"alarm-management", "maintenance-workorders", "issue-tracker"}


def get_json(url: str) -> Any:
    """GET a URL and parse the JSON body."""
    with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
        return json.loads(response.read())


def run_chat(base_url: str, message: str) -> list[dict[str, Any]]:
    """POST a chat message and return the events of the run."""
    request = urllib.request.Request(  # noqa: S310 - URL given by the operator
        f"{base_url}/api/chat",
        data=json.dumps({"message": message}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
        body = response.read().decode("utf-8")
    events = []
    for block in body.split("\n\n"):
        data = [line[len("data: ") :] for line in block.splitlines() if line.startswith("data: ")]
        if data:
            events.append(json.loads("\n".join(data)))
    return events


def check(condition: bool, description: str) -> None:
    """Print the outcome of one check and stop at the first failure."""
    print(f"  [{'ok' if condition else 'FAILED'}] {description}")
    if not condition:
        sys.exit(1)


def main() -> None:
    """Run the checks."""
    base_url = (sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE_URL).rstrip("/")
    print(f"Smoke test against {base_url}")

    servers = get_json(f"{base_url}/api/mcp/servers")["servers"]
    available = {server["name"] for server in servers if server["status"] == "available"}
    check(available == EXPECTED_SERVERS, f"three MCP servers discovered: {sorted(available)}")
    check(sum(len(server["tools"]) for server in servers) == 23, "23 tools discovered")

    documents = get_json(f"{base_url}/api/rag/documents")["documents"]
    check(len(documents) == 14, f"{len(documents)} documents indexed")

    events = run_chat(base_url, ACCEPTANCE_REQUEST)
    by_type = {event["type"]: event["data"] for event in events}
    check(by_type.get("run_completed", {}).get("status") == "completed", "run completed")

    steps = by_type["answer_completed"]["steps"]
    used = {step["server"] for step in steps if step["server"]}
    check(len(steps) == 9, f"{len(steps)} steps executed")
    check(all(step["status"] == "completed" for step in steps), "every step completed")
    check(used == {"alarm-management", "maintenance-workorders"}, f"servers used: {sorted(used)}")

    evidence = by_type["evidence_ready"]["evidence"]
    identifiers = {item["id"] for item in evidence["tools"] + evidence["documents"]}
    check(evidence["retrieval_confidence"] in ("high", "medium"), "documents retrieved")

    answer = by_type["answer_completed"]["answer"]
    statements = [
        answer["summary"],
        *answer["findings"],
        *answer["contributing_factors"],
        *answer["recommended_actions"],
    ]
    cited = {citation for statement in statements for citation in statement["citations"]}
    check(bool(cited) and cited <= identifiers, "every citation refers to existing evidence")
    check(any(c.startswith("T") for c in cited), "tool evidence is cited")
    check(any(c.startswith("D") for c in cited), "document evidence is cited")
    print("Smoke test passed.")


if __name__ == "__main__":
    main()
