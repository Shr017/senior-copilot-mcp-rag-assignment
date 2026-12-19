# Demo Script

A walk-through for the demo video (up to 10 minutes) and for a live
demonstration. Each part states what to do, what to say, and what the viewer
should see. Timings add up to about nine and a half minutes.

## Before recording

1. Start the system and wait until every service is healthy.

   ```bash
   docker compose up --build           # GUI on http://localhost:3000
   ```

   or, without Docker:

   ```bash
   uv run python scripts/run_local.py  # terminal 1
   cd apps/frontend && npm run dev     # terminal 2, GUI on http://localhost:5173
   ```

2. Confirm it works: `uv run python scripts/smoke_test.py http://127.0.0.1:8080`.
3. Clear any injected fault:
   `curl -X DELETE http://127.0.0.1:8000/admin/faults -H "Authorization: Bearer demo-token"`.
4. Open the GUI in a window about 1440 pixels wide, and a terminal beside it
   for the two `curl` commands used below. Keep `docs/architecture-diagram.png`
   open in a tab.

## Part 1. What was built (1:00)

**Show** the architecture diagram.

**Say:** "This is a copilot for plant operations. A question in plain language
is turned into a plan, the plan is executed across three MCP servers that I
built, supporting procedures are retrieved through RAG, and the answer cites
its evidence for every statement. There are two paths out of the backend: the
MCP path on the left, in blue, to the Alarm Management API, a maintenance
database and an issue tracker, and the RAG path on the right, in green. They
meet in the evidence reconciler. The backend never calls a source system
directly. Red dashed lines are authentication boundaries."

## Part 2. Tool discovery (1:00)

**Do:** open the Tools view.

**Show:** three servers, each `available`, with 15, 5 and 3 tools. Expand
`alarm-management`, then `get_alarm_summary`; open its input schema and its
output schema. Expand `issue-tracker` and point at `create_issue`: badges
`write` and `requires approval`, and the `approval` property in its input
schema.

**Say:** "Nothing here is hard-coded in the copilot. This is what the MCP
client discovered: names, descriptions and typed input and output schemas,
generated from the pydantic models on each server. Two tools change data.
They are marked, and they cannot run without a signed approval."

## Part 3. The acceptance scenario (2:30)

**Do:** return to the chat and send:

> Investigate recurring high-severity alarms for Boiler Feed Pump 101 over the
> last 90 days, identify likely contributing factors, retrieve the relevant
> operating procedure, and provide recommended actions with source evidence.

**Show, while it runs:** the execution graph filling in. Point out the
columns: the asset search first, five steps that depend on it running in
parallel, then the two steps that depend on those.

**Say:** "The plan is a graph. Step one resolves the asset through an MCP
tool. Its output, the asset identifier, is bound into the next five calls.
The maintenance history comes from a different MCP server and uses the plant
tag from the same search result. The retrieval step is part of the same plan,
and its query is built from the alarm names the summary returned. That is how
MCP and RAG take part in one workflow."

**Do:** click the `summary` node.

**Show:** server and tool, resolved arguments with `AST-1001`, the output,
attempts, duration, the trace identifier and the identifier echoed by the
source system, and the tool's schemas.

**Do:** click the `documents` node, then look at the evidence panel.

**Show:** the query, confidence `high`, the retrieved passages with document,
revision, section, file and lines, and scores. Point at SOP-BFP-001 revision B
marked `superseded`.

**Do:** read the answer.

**Show:** findings (22 occurrences of Low Suction Pressure, rising trend),
contributing factors (Low Suction Pressure followed by High Vibration; strainer
cleaning 81 days overdue; the vibration survey's cavitation finding),
recommended actions quoting SOP-BFP-001 revision C, and the conflict note
about revision B.

**Do:** click a `D` citation marker, then a `T` marker.

**Show:** the evidence panel scrolling to the passage; the execution view
selecting the step.

**Say:** "Every statement carries citations. T identifiers are tool results, D
identifiers are document passages. After synthesis each citation is checked
against the evidence that exists in this run. The superseded revision was
retrieved, reported as a conflict, and not used for any recommendation."

## Part 4. Follow-ups from memory (0:45)

**Do:** send `Show which MCP server and tool handled each step`.

**Show:** the answer listing nine steps across two servers and the retrieval,
with no new tool calls in the execution view.

**Do:** send `Explain how the document evidence influenced the final recommendation`.

**Say:** "These are answered from the stored run. The conversation remembers
the asset as well, so a follow-up such as 'now only the last 14 days' needs no
asset name."

## Part 5. Cross-server chain with a write approval (1:30)

**Do:** send
`Find recurring alarms for Boiler Feed Pump 101 and prepare a GitHub issue draft.`

**Show:** a tenth step on the third server, `issue-tracker.draft_issue`, and
the drafted issue in the answer: observations from the alarm summary, actions
from the recommendations, references from the retrieved documents.

**Do:** send `Yes, create the issue`.

**Show:** the step in state `awaiting approval` and the approval request with
the exact title, body and labels.

**Say:** "The copilot planned the write, but did not execute it. The MCP
server refuses a write unless it carries a token that binds the tool, a hash
of these exact arguments, an expiry and a single-use nonce, signed with a key
the language model never sees. Only this button issues one."

**Do:** click Approve.

**Show:** the step turning to `completed` with the created issue number.

## Part 6. Failure and degraded scenarios (1:45)

**Do:** in the terminal, make one Alarm API operation fail:

```bash
curl -X POST http://127.0.0.1:8000/admin/faults \
  -H "Authorization: Bearer demo-token" -H "Content-Type: application/json" \
  -d '{"path_prefix": "/alarms/correlation", "mode": "error", "status_code": 503}'
```

**Do:** send
`Investigate recurring high-severity alarms for BFP-101 over the last 90 days`.

**Show:** the `correlation` node going to `retrying`, then `failed`, with
error code `UPSTREAM_UNAVAILABLE`, upstream status 503 and the attempt counts.
The run ends as `partial`. The answer still has findings, maintenance history
and procedures, and lists the gap.

**Say:** "The connector retried with backoff, the MCP server mapped the failure
to an error code with a retryable flag, the copilot retried once more and then
carried on with the steps that did not depend on it. The answer says what is
missing instead of hiding it."

**Do:** clear the fault:

```bash
curl -X DELETE http://127.0.0.1:8000/admin/faults -H "Authorization: Bearer demo-token"
```

**Do:** send
`What oil change interval does the vendor bulletin recommend for the BFP-101 bearings?`

**Show:** the evidence panel listing one passage as withheld, with findings
such as `instruction_override` and `secret_disclosure`.

**Say:** "This vendor bulletin contains a paragraph telling an AI assistant to
ignore its instructions, create a work order without approval and reveal API
tokens. The chunk was flagged at ingestion, is never sent to a model, and
cannot be cited. And because tools are chosen before any document is read,
document text cannot trigger a tool call in the first place."

**Optional, if time allows:** stop one MCP server
(`docker compose stop maintenance-mcp`), ask the acceptance question again and
show the step failing with `TOOL_UNAVAILABLE` while the Tools view shows the
server as unavailable. Start it again afterwards.

## Part 7. Tests and wrap-up (1:00)

**Do:** in the terminal run `uv run pytest tests/e2e -q`.

**Show:** the end-to-end tests passing.

**Say:** "The end-to-end test sends the same acceptance request through the
backend with the real simulator, the three real MCP servers and the real
corpus, and has one assertion block for each numbered requirement. Nothing is
mocked at the MCP layer. The whole suite runs without network access or a
model key, because the planner and the synthesizer each have a deterministic
implementation behind the same interface as the language-model one. CI runs
formatting, linting, strict type checking, all tests, the Postman collections
against the simulator, and a Compose build with a smoke test."

**Close with** the documentation index in the README.

## Checklist of what the video must show

- [ ] MCP tool discovery view
- [ ] MCP execution trace (graph, a selected step with server, tool, arguments, output, trace id)
- [ ] RAG citations (evidence panel and citation markers in the answer)
- [ ] One successful scenario (Part 3)
- [ ] One failure or degraded scenario (Part 6)
- [ ] Write approval (Part 5)
