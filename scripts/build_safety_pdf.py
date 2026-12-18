"""Build the PDF edition of safety instruction SAF-005 for the RAG corpus.

The corpus needs one document in PDF form so that the PDF loader and page
citations are exercised against a real file. The text of the instruction lives
in this script and the PDF is generated from it, so the committed PDF can
always be reproduced:

    python scripts/build_safety_pdf.py [--output PATH]

The build is invariant: the same script produces the same bytes, which keeps
the ingestion content hash stable between builds.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer

DOCUMENT_NUMBER = "SAF-005"
REVISION = "B"
TITLE = "Isolation and Lockout of Rotating Equipment"
COMPANY = "Tarnwick Operating Company"
DEFAULT_OUTPUT = Path(__file__).resolve().parent.parent / "rag" / "documents" / "saf-005.pdf"

PAGE_MARGIN = 22 * mm
FOOTER_HEIGHT = 12 * mm
BODY_FONT_SIZE = 10.5
BODY_LEADING = 15
PARAGRAPH_GAP = 5
TITLE_FONT_SIZE = 18
TITLE_GAP = 6
FOOTER_FONT_SIZE = 8


@dataclass(frozen=True, slots=True)
class Section:
    """One numbered section: a heading followed by its paragraphs."""

    heading: str
    paragraphs: tuple[str, ...] = ()

    @property
    def is_subsection(self) -> bool:
        """Return True for headings numbered below the top level, such as 4.2."""
        return "." in self.heading.split(" ", 1)[0]


SECTIONS: tuple[Section, ...] = (
    Section(
        "1 Purpose",
        (
            "This instruction sets the minimum requirements for isolating rotating equipment "
            "from every source of energy before maintenance, inspection or cleaning work "
            "starts. It exists to prevent injury from unexpected start-up, from stored "
            "pressure and from the release of hot or hazardous fluid.",
            "The instruction is mandatory. A work order alone is not permission to start "
            "work. Work on rotating equipment starts only when the isolation described here "
            "is in place, has been proved and is recorded on the isolation certificate.",
        ),
    ),
    Section(
        "2 Scope",
        (
            "The instruction applies at NorthPlant, SouthPlant and EastRefinery to pumps, "
            "compressors, fans, turbines and the electric motors that drive them. It covers "
            "electrical, mechanical, process, hydraulic, pneumatic and thermal energy.",
            "It applies to company employees and to contractors. Vendor service engineers "
            "work under the isolation of the site and hold their own personal lock.",
            "Work on instrument loops that does not expose a person to moving parts or to "
            "process fluid is outside this instruction and follows the instrument "
            "maintenance procedure.",
        ),
    ),
    Section("3 Roles and responsibilities"),
    Section(
        "3.1 Shift supervisor",
        (
            "The shift supervisor is the isolating authority for the unit. The shift "
            "supervisor approves the isolation plan, confirms that the standby machine is in "
            "service where one exists, and signs the isolation certificate before the permit "
            "to work is issued.",
        ),
    ),
    Section(
        "3.2 Authorised isolator",
        (
            "The authorised isolator is an operator or electrician trained and appointed in "
            "writing. The authorised isolator carries out the isolation, fits the isolation "
            "locks and tags, and demonstrates the proof of isolation to the lock holder.",
        ),
    ),
    Section(
        "3.3 Lock holder",
        (
            "Every person who works on the equipment is a lock holder. Each lock holder fits "
            "a personal lock to the lock box and keeps the key on their person for as long "
            "as they are exposed to the hazard. A personal lock is never lent, shared or "
            "removed by another person except under section 7.",
        ),
    ),
    Section(
        "4 Isolation sequence",
        (
            "The sequence below is followed in order. A step that cannot be completed stops "
            "the isolation and is reported to the shift supervisor.",
        ),
    ),
    Section(
        "4.1 Prepare",
        (
            "Identify the equipment by its tag on the work order and at the machine. Confirm "
            "the two agree. Identify every energy source from the isolation plan and the "
            "piping and instrument diagram. Tell the control room which alarms will be "
            "shelved for the duration of the work and record the shelving in the shift log.",
        ),
    ),
    Section(
        "4.2 Shut down and isolate",
        (
            "Stop the machine from the control system and confirm that it has come to rest. "
            "Open the motor circuit breaker and rack it out. Close the suction and discharge "
            "block valves. Close the minimum flow recirculation valve and any warm-up, seal "
            "flush or balance line that can pressurise the casing.",
        ),
    ),
    Section(
        "4.3 Lock and tag",
        (
            "Fit an isolation lock and a danger tag to the racked-out breaker and to each "
            "closed valve. Place the keys of the isolation locks in the lock box. The "
            "authorised isolator and every lock holder then fit a personal lock to the lock "
            "box. The tag states the equipment tag, the work order number, the name of the "
            "authorised isolator and the date.",
        ),
    ),
    Section(
        "4.4 Prove the isolation",
        (
            "Attempt a start from the local control station and confirm that the machine "
            "does not start. Return the local switch to the off position. Open the casing "
            "vent and drain and confirm that the pressure gauge reads zero and that flow "
            "from the drain stops. Leave the vent and drain open for the duration of the "
            "work unless the isolation plan states otherwise.",
            "The proof is witnessed by at least one lock holder. If the pressure does not "
            "fall to zero, a block valve is passing. Stop, close the vent and drain, and "
            "report to the shift supervisor. Do not start work against a passing valve.",
        ),
    ),
    Section(
        "5 Additional requirements for pumps",
        (
            "Boiler feed pumps BFP-101 and BFP-102 handle feedwater at about 105 C from "
            "deaerator DA-110. The casing and the suction strainer housing hold hot water "
            "under pressure after the pump has stopped. Allow the casing to cool below 50 C "
            "before the drain is opened fully, and wear a face shield and thermal gloves.",
            "Before a suction strainer is opened for cleaning, the pump is changed over to "
            "the standby pump under the operating procedure, the pump is isolated under "
            "section 4, and the strainer housing is vented and drained until the "
            "differential pressure gauge and the casing gauge both read zero. The strainer "
            "cover bolts are slackened in sequence and the cover is cracked open away from "
            "the body before the last bolts are removed.",
            "A pump that was stopped because of a seal leak is treated as contaminated. "
            "Barricade the area and wash down the baseplate before work starts.",
        ),
    ),
    Section(
        "6 Removal of isolation and return to service",
        (
            "When the work is complete the lead technician confirms that guards are "
            "refitted, tools are removed and the casing is closed. Each lock holder removes "
            "their own personal lock. The authorised isolator removes the isolation locks "
            "and tags in the reverse order of fitting, closes the vent and drain, opens the "
            "suction valve slowly and vents the casing until it is full of liquid.",
            "The shift supervisor signs off the isolation certificate. The machine is test "
            "run under the operating procedure before it is declared available. Alarms "
            "shelved for the work are unshelved and the shift log is updated.",
        ),
    ),
    Section(
        "7 Removal of a personal lock in the absence of the lock holder",
        (
            "A personal lock is removed by another person only when the lock holder has "
            "left the site and cannot return. The shift supervisor contacts the lock holder "
            "by telephone, confirms that the person is not at the equipment, inspects the "
            "equipment in person and records the removal on the isolation certificate. The "
            "lock holder is told of the removal before their next shift starts.",
        ),
    ),
    Section(
        "8 Records",
        (
            "The isolation certificate is attached to the work order when the work order is "
            "closed and is retained for 3 years. Deviations from this instruction are "
            "reported as safety observations and reviewed monthly by the Health, Safety and "
            "Environment Manager.",
        ),
    ),
)


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    body = ParagraphStyle(
        "Body",
        parent=base["BodyText"],
        fontSize=BODY_FONT_SIZE,
        leading=BODY_LEADING,
        alignment=TA_LEFT,
        spaceAfter=PARAGRAPH_GAP,
    )
    return {
        "title": ParagraphStyle("DocTitle", parent=base["Title"], fontSize=TITLE_FONT_SIZE),
        "section": ParagraphStyle(
            "Section", parent=base["Heading2"], spaceBefore=10, keepWithNext=True
        ),
        "subsection": ParagraphStyle(
            "Subsection", parent=base["Heading3"], spaceBefore=6, keepWithNext=True
        ),
        "body": body,
    }


def _draw_footer(canvas: Canvas, document: SimpleDocTemplate) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", FOOTER_FONT_SIZE)
    footer = f"{COMPANY} | {DOCUMENT_NUMBER} rev {REVISION} | {TITLE} | Page {document.page}"
    canvas.drawString(PAGE_MARGIN, FOOTER_HEIGHT, footer)
    canvas.restoreState()


def _story() -> list[Flowable]:
    styles = _styles()
    story: list[Flowable] = [Paragraph(TITLE, styles["title"]), Spacer(1, TITLE_GAP)]
    for section in SECTIONS:
        heading_style = styles["subsection"] if section.is_subsection else styles["section"]
        story.append(Paragraph(section.heading, heading_style))
        story.extend(Paragraph(text, styles["body"]) for text in section.paragraphs)
    return story


def build_pdf(output: Path) -> Path:
    """Write the safety instruction to ``output`` and return the path."""
    output.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(output),
        pagesize=A4,
        leftMargin=PAGE_MARGIN,
        rightMargin=PAGE_MARGIN,
        topMargin=PAGE_MARGIN,
        bottomMargin=PAGE_MARGIN,
        title=f"{DOCUMENT_NUMBER} {TITLE}",
        author=COMPANY,
        invariant=1,
    )
    document.build(_story(), onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return output


def main() -> None:
    """Parse the command line and build the PDF."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="where to write")
    arguments = parser.parse_args()
    written = build_pdf(arguments.output)
    print(f"wrote {written}")


if __name__ == "__main__":
    main()
