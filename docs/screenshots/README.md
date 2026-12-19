# Screenshots

Taken from the running application in offline mode, with the three MCP
servers, the Alarm API simulator and the backend started by
`python scripts/run_local.py` and the GUI served by `npm run dev`. The window
is 1600 by 1000 pixels. The parts of [the demo script](../demo-script.md) show
the same screens in motion.

Reading the screens: an edge of the execution graph has the colour of the
state of the step it leads to, the square mark beside a tool carries the
colour of its MCP server (`AM` alarm-management, `MW` maintenance-workorders,
`IT` issue-tracker), and a citation of a document (`D1`) is drawn in the
accent colour while a citation of a tool result (`T1`) is neutral. The theme
follows the operating system; the switch in the header overrides it.

| File | What it shows |
|---|---|
| [01-investigation-graph.png](01-investigation-graph.png) | The acceptance request: the answer with its citation markers, the execution graph of nine steps on two MCP servers and the document index, and the evidence panel |
| [02-execution-timeline.png](02-execution-timeline.png) | The same run as a timeline: which server and tool handled each step, when it ran and for how long |
| [03-step-inspection.png](03-step-inspection.png) | One step opened: resolved arguments, output, trace identifier, attempts and the tool's schemas |
| [04-answer-citations-evidence.png](04-answer-citations-evidence.png) | A citation followed from the answer to the passage it names, with document, revision, section, file, lines and scores |
| [05-followup-recall.png](05-followup-recall.png) | The follow-up "Which MCP server handled each step?", answered from the stored run without calling a tool again |
| [06-mcp-discovery.png](06-mcp-discovery.png) | The servers and tools as discovered at run time, with status, protocol version and what each tool may do |
| [07-tool-schema.png](07-tool-schema.png) | The input schema of a discovered tool |
| [08-document-corpus.png](08-document-corpus.png) | The indexed documents with type, revision, status and number of chunks |
| [09-approval-required.png](09-approval-required.png) | "Yes, create the issue": nothing is written; the exact arguments of the write wait for a decision |
| [10-approval-executed.png](10-approval-executed.png) | The same request after approval: the write was carried out and its result is shown |
| [11-source-failure-partial-answer.png](11-source-failure-partial-answer.png) | The Alarm API returns 503 for one endpoint: the step fails after a retry, the other steps complete, and the answer names the gap |
| [12-retry-and-error-detail.png](12-retry-and-error-detail.png) | The failed step: error code, upstream status, attempts and the retry that preceded the failure |
| [13-prompt-injection-withheld.png](13-prompt-injection-withheld.png) | A passage carrying injected instructions is listed as withheld, with the rules it matched, and is neither used nor cited |
| [14-no-supporting-document.png](14-no-supporting-document.png) | A question the documents do not cover: the copilot says so and answers nothing from memory |
| [15-dark-theme.png](15-dark-theme.png) | The acceptance request in the dark theme, with one step of the graph selected |
