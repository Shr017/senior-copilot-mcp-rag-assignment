"""Draw docs/architecture-diagram.png.

    python scripts/build_architecture_diagram.py

The diagram is drawn from the coordinates below, so it is versioned with the
code and can be regenerated after a change. It shows the two paths that leave
the copilot backend, the MCP path and the RAG path, the authentication
boundaries on the way to each source system, and where trace identifiers and
logs are produced. Requires Pillow.
"""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUTPUT = Path(__file__).resolve().parent.parent / "docs" / "architecture-diagram.png"
WIDTH, HEIGHT = 2000, 1340
SCALE = 1

BACKGROUND = "#FBFAF7"
INK = "#1F2933"
MUTED = "#52606D"
NEUTRAL_FILL, NEUTRAL_LINE = "#FFFFFF", "#9AA5B1"
CORE_FILL, CORE_LINE = "#F3F0E8", "#7B8794"
MCP_FILL, MCP_LINE = "#E6EFFA", "#2F6FB5"
RAG_FILL, RAG_LINE = "#E4F3EA", "#2E7D5B"
SOURCE_FILL, SOURCE_LINE = "#FFF4E0", "#B7791F"
AUTH = "#C53030"
OBSERVE_FILL, OBSERVE_LINE = "#F1ECF8", "#6B46C1"


@dataclass(frozen=True, slots=True)
class Box:
    """A labelled rectangle."""

    x: int
    y: int
    width: int
    height: int

    @property
    def left(self) -> tuple[int, int]:
        return self.x, self.y + self.height // 2

    @property
    def right(self) -> tuple[int, int]:
        return self.x + self.width, self.y + self.height // 2

    @property
    def top(self) -> tuple[int, int]:
        return self.x + self.width // 2, self.y

    @property
    def bottom(self) -> tuple[int, int]:
        return self.x + self.width // 2, self.y + self.height


class Canvas:
    """Thin drawing helpers over Pillow."""

    def __init__(self) -> None:
        self.image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
        self.draw = ImageDraw.Draw(self.image)
        self.title_font = ImageFont.load_default(size=34)
        self.head_font = ImageFont.load_default(size=22)
        self.body_font = ImageFont.load_default(size=17)
        self.small_font = ImageFont.load_default(size=15)

    def box(self, box: Box, title: str, lines: list[str], fill: str, line: str) -> None:
        self.draw.rounded_rectangle(
            (box.x, box.y, box.x + box.width, box.y + box.height),
            radius=10,
            fill=fill,
            outline=line,
            width=3,
        )
        self.draw.text((box.x + 16, box.y + 12), title, font=self.head_font, fill=INK)
        for index, text in enumerate(lines):
            self.draw.text(
                (box.x + 16, box.y + 46 + index * 23), text, font=self.body_font, fill=MUTED
            )

    def region(self, box: Box, title: str, line: str) -> None:
        self.draw.rounded_rectangle(
            (box.x, box.y, box.x + box.width, box.y + box.height), radius=14, outline=line, width=2
        )
        self.draw.text((box.x + 16, box.y + 10), title, font=self.head_font, fill=line)

    def arrow(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        colour: str = INK,
        label: str = "",
        dashed: bool = False,
    ) -> None:
        if dashed:
            self._dashed_line(start, end, colour)
        else:
            self.draw.line((start, end), fill=colour, width=3)
        self._arrow_head(start, end, colour)
        if label:
            middle = ((start[0] + end[0]) // 2 + 8, (start[1] + end[1]) // 2 - 22)
            self.draw.text(middle, label, font=self.small_font, fill=colour)

    def _dashed_line(self, start: tuple[int, int], end: tuple[int, int], colour: str) -> None:
        length = max(abs(end[0] - start[0]), abs(end[1] - start[1]))
        steps = max(1, length // 14)
        for step in range(0, steps, 2):
            a = (
                start[0] + (end[0] - start[0]) * step // steps,
                start[1] + (end[1] - start[1]) * step // steps,
            )
            b = (
                start[0] + (end[0] - start[0]) * (step + 1) // steps,
                start[1] + (end[1] - start[1]) * (step + 1) // steps,
            )
            self.draw.line((a, b), fill=colour, width=3)

    def _arrow_head(self, start: tuple[int, int], end: tuple[int, int], colour: str) -> None:
        size = 11
        if abs(end[0] - start[0]) >= abs(end[1] - start[1]):
            direction = 1 if end[0] >= start[0] else -1
            points = [
                end,
                (end[0] - direction * size * 2, end[1] - size),
                (end[0] - direction * size * 2, end[1] + size),
            ]
        else:
            direction = 1 if end[1] >= start[1] else -1
            points = [
                end,
                (end[0] - size, end[1] - direction * size * 2),
                (end[0] + size, end[1] - direction * size * 2),
            ]
        self.draw.polygon(points, fill=colour)

    def note(self, position: tuple[int, int], text: str, colour: str = MUTED) -> None:
        self.draw.text(position, text, font=self.small_font, fill=colour)


def build() -> Image.Image:
    """Lay out and draw the diagram."""
    canvas = Canvas()
    canvas.draw.text(
        (40, 28),
        "Multi-MCP Enterprise Operations Copilot: architecture",
        font=canvas.title_font,
        fill=INK,
    )
    canvas.note(
        (42, 76),
        "Blue: MCP path.  Green: RAG path.  Red dashed: authentication boundary.  "
        "Both paths meet in the evidence reconciler and the synthesizer.",
    )

    gui = Box(40, 120, 560, 110)
    canvas.box(
        gui,
        "GUI (React + TypeScript)",
        [
            "Chat, tool discovery, execution graph and timeline,",
            "evidence panel, approval of writes",
        ],
        NEUTRAL_FILL,
        NEUTRAL_LINE,
    )
    llm = Box(1420, 120, 540, 110)
    canvas.box(
        llm,
        "Language model port (replaceable)",
        ["OpenAI, Azure OpenAI, or offline:", "rule-based planner and template synthesizer"],
        NEUTRAL_FILL,
        NEUTRAL_LINE,
    )

    backend = Box(40, 290, 1920, 330)
    canvas.region(backend, "Copilot backend (FastAPI): orchestration layer", CORE_LINE)
    planner = Box(70, 345, 290, 120)
    validator = Box(390, 345, 290, 120)
    executor = Box(710, 345, 290, 120)
    reconciler = Box(1030, 345, 290, 120)
    synthesizer = Box(1350, 345, 290, 120)
    store = Box(1670, 345, 260, 120)
    canvas.box(
        planner,
        "Planner",
        ["Intent, entities, plan (DAG)", "LLM or rule-based"],
        CORE_FILL,
        CORE_LINE,
    )
    canvas.box(
        validator,
        "Plan validator",
        ["Checks tools and schemas", "of the discovered catalogue"],
        CORE_FILL,
        CORE_LINE,
    )
    canvas.box(
        executor,
        "Executor",
        ["Bindings, retries, partial", "failure, run events (SSE)"],
        CORE_FILL,
        CORE_LINE,
    )
    canvas.box(
        reconciler,
        "Evidence reconciler",
        ["T and D evidence, gaps,", "revision conflicts"],
        CORE_FILL,
        CORE_LINE,
    )
    canvas.box(
        synthesizer,
        "Synthesizer",
        ["Grounded answer, citation", "check, LLM or template"],
        CORE_FILL,
        CORE_LINE,
    )
    canvas.box(
        store,
        "Run store (SQLite)",
        ["Conversations, runs,", "traces, approvals"],
        NEUTRAL_FILL,
        NEUTRAL_LINE,
    )
    for left, right in (
        (planner, validator),
        (validator, executor),
        (executor, reconciler),
        (reconciler, synthesizer),
    ):
        canvas.arrow(left.right, right.left)
    canvas.arrow(synthesizer.right, store.left)

    registry = Box(430, 500, 560, 95)
    canvas.box(
        registry,
        "Tool registry: MCP client",
        ["Discovery, schema-aware invocation, timeout, retry"],
        MCP_FILL,
        MCP_LINE,
    )
    retrieval = Box(1100, 500, 520, 95)
    canvas.box(
        retrieval,
        "Retrieval service",
        ["Hybrid search, rank fusion, rerank, confidence"],
        RAG_FILL,
        RAG_LINE,
    )
    approval = Box(70, 500, 320, 95)
    canvas.box(approval, "Approval service", ["Signs write approvals (HMAC)"], CORE_FILL, AUTH)
    canvas.arrow(
        (executor.x + 90, executor.y + executor.height), (registry.x + 370, registry.y), MCP_LINE
    )
    canvas.arrow(approval.right, registry.left, AUTH)
    canvas.arrow(
        (executor.x + 230, executor.y + executor.height), (retrieval.x + 60, retrieval.y), RAG_LINE
    )

    canvas.arrow(
        (gui.x + 200, gui.y + gui.height),
        (gui.x + 200, backend.y),
        label="HTTP + server-sent events",
    )
    canvas.arrow(
        (llm.x + 300, llm.y + llm.height),
        (llm.x + 300, backend.y),
        label="JSON plans and answers, validated",
    )

    alarm_mcp = Box(40, 700, 410, 130)
    maintenance_mcp = Box(480, 700, 410, 130)
    issues_mcp = Box(920, 700, 410, 130)
    canvas.box(
        alarm_mcp,
        "MCP server: alarm-management",
        ["15 typed tools, read-only", "Validation, error mapping, retry"],
        MCP_FILL,
        MCP_LINE,
    )
    canvas.box(
        maintenance_mcp,
        "MCP server: maintenance-workorders",
        ["5 tools, create needs approval", "Parameterised SQL"],
        MCP_FILL,
        MCP_LINE,
    )
    canvas.box(
        issues_mcp,
        "MCP server: issue-tracker",
        ["3 tools, create needs approval", "Drafting, duplicate check"],
        MCP_FILL,
        MCP_LINE,
    )
    for server in (alarm_mcp, maintenance_mcp, issues_mcp):
        canvas.arrow(
            (registry.x + 280, registry.y + registry.height), server.top, AUTH, dashed=True
        )
    canvas.note((40, 628), "Streamable HTTP, bearer token per server, trace id in _meta", AUTH)

    alarm_api = Box(40, 930, 410, 140)
    maintenance_db = Box(480, 930, 410, 140)
    github = Box(920, 930, 410, 140)
    canvas.box(
        alarm_api,
        "Alarm Management API",
        ["Simulator of the source system", "15 endpoints from the Postman", "collections"],
        SOURCE_FILL,
        SOURCE_LINE,
    )
    canvas.box(
        maintenance_db,
        "Maintenance database",
        ["SQLite: work orders,", "preventive tasks"],
        SOURCE_FILL,
        SOURCE_LINE,
    )
    canvas.box(
        github,
        "GitHub Issues",
        ["REST API, or a local store", "when no token is set"],
        SOURCE_FILL,
        SOURCE_LINE,
    )
    canvas.arrow(
        alarm_mcp.bottom, alarm_api.top, AUTH, label="Bearer + trace_id headers", dashed=True
    )
    canvas.arrow(maintenance_mcp.bottom, maintenance_db.top, INK, label="SQL")
    canvas.arrow(issues_mcp.bottom, github.top, AUTH, label="Bearer", dashed=True)

    index = Box(1400, 700, 560, 130)
    canvas.box(
        index,
        "Retrieval index",
        [
            "Vector index (Qdrant): embeddings + chunk payload",
            "BM25 index built in memory from the same chunks",
        ],
        RAG_FILL,
        RAG_LINE,
    )
    ingestion = Box(1400, 930, 270, 140)
    canvas.box(
        ingestion,
        "Ingestion pipeline",
        ["Extract, chunk,", "scan for injection,", "embed, upsert"],
        RAG_FILL,
        RAG_LINE,
    )
    corpus = Box(1700, 930, 260, 140)
    canvas.box(
        corpus,
        "Document store",
        ["rag/documents", "Markdown, text, PDF", "14 documents"],
        SOURCE_FILL,
        SOURCE_LINE,
    )
    canvas.arrow(
        (retrieval.x + 400, retrieval.y + retrieval.height),
        (index.x + 100, index.y),
        RAG_LINE,
        label="query + filters",
    )
    canvas.arrow(
        ingestion.top, (ingestion.x + ingestion.width // 2, index.y + index.height), RAG_LINE
    )
    canvas.arrow(corpus.left, ingestion.right, RAG_LINE)

    observe = Box(40, 1150, 1920, 150)
    canvas.box(
        observe,
        "Observability and security, on every hop",
        [
            "Structured JSON logs with request id, conversation id, trace id, MCP server, MCP tool, duration, outcome, API status, retry count,",
            "retrieval query, document ids and scores, model latency.  Secrets are redacted before a line is written.",
            "One trace id travels GUI request -> backend -> MCP _meta -> trace_id header of the Alarm API, and is echoed back to the step record.",
            "Writes run only with an approval token signed after a person approves the exact arguments; the model never holds the key.",
        ],
        OBSERVE_FILL,
        OBSERVE_LINE,
    )
    return canvas.image


def main() -> None:
    """Write the PNG."""
    build().save(OUTPUT, optimize=True)
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
