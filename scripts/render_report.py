"""Render the edited report source and public aggregate measurements with ReportLab."""

from pathlib import Path
import json, re
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path("docs/reports")
NAVY = "#122D45"
TEAL = "#006F70"
GOLD = "#E7AC42"
INK = "#253E50"
MUTED = "#4F6778"
FAINT = "#E9F2F3"
WHITE = "#FFFFFF"
for alias, font in [
    ("Body", "Sans"),
    ("Bold", "Sans-Bold"),
    ("Book", "Serif"),
    ("Mono", "SansMono"),
]:
    pdfmetrics.registerFont(
        TTFont(alias, "/usr/share/fonts/truetype/dejavu/DejaVu" + font + ".ttf")
    )
W, H = A4


def draw(x, y, text, size=10, font="Body", color=INK, right=False):
    width = pdfmetrics.stringWidth(text, font, size)
    if x + width > W - 29 and not right or right and x - width < 28:
        raise ValueError(text)
    c.setFillColor(HexColor(color))
    c.setFont(font, size)
    (c.drawRightString if right else c.drawString)(x, H - y, text)


def rect(x, y, w, h, color):
    c.setFillColor(HexColor(color))
    c.rect(x, H - y - h, w, h, fill=1, stroke=0)


def paragraph(text, y, font="Body", size=10.6, color=INK):
    for line in simpleSplit(text, font, size, 490):
        draw(52, y, line, size, font, color)
        y += size * 1.48
    return y + 9


def frame(page):
    rect(0, 0, W, 6, TEAL)
    draw(52, 41, "MEDQUERY    /    CORPUS RESEARCH", 9, "Bold", TEAL)
    draw(W - 52, 41, "ENSIA     •     DEC 2026", 9, "Body", MUTED, True)
    rect(52, 784, 491, 1, FAINT)
    draw(52, 807, "R1    /    Multilingual medical evidence", 9, "Body", MUTED)
    draw(W - 52, 807, f"{page:02}", 10, "Bold", NAVY, True)


def table(lines, y):
    widths = list(map(int, lines.pop(0).split()))
    if sum(widths) != 491:
        raise ValueError(widths)
    for i, line in enumerate(lines):
        cells = line.split("|")
        assert len(cells) == len(widths)
        rect(52, y - 14, 491, 21, NAVY if not i else FAINT if i % 2 else "#F6F9FA")
        x = 52
        for w, label in zip(widths, cells):
            face = "Body" if i else "Bold"
            if pdfmetrics.stringWidth(label, face, 9.3) > w - 13:
                raise ValueError(label)
            draw(x + 7, y, label, 9.3, face, INK if i else WHITE)
            x += w
        y += 22
    return y + 11


def chart(lines, y):
    items = [(l.split("|")[0], int(l.split("|")[1].replace(",", ""))) for l in lines]
    top = max(v for _, v in items)
    for label, v in items:
        draw(52, y, label, 9.5, "Bold")
        rect(219, y - 9, 248, 9, FAINT)
        rect(219, y - 9, 248 * v / top, 9, TEAL)
        draw(542, y, f"{v:,}", 9.5, "Bold", NAVY, True)
        y += 21
    return y + 6


def diagram(lines, y):
    for j, line in enumerate(lines):
        boxes = line.split("|")
        w = 491 / len(boxes)
        for i, label in enumerate(boxes):
            x = 52 + i * w
            rect(x, y - 15, w - 3, 26, TEAL if j % 2 else NAVY)
            if pdfmetrics.stringWidth(label, "Bold", 9.1) > w - 9:
                raise ValueError(label)
            draw(x + 8, y + 1, label, 9.1, "Bold", WHITE)
        if j < len(lines) - 1:
            for i in range(len(boxes)):
                draw(47 + (i + .5) * w, y + 22, "↓", 12, "Bold", TEAL)
        y += 39
    return y + 2


def value(m):
    v = stats
    for field in m[1].split("."):
        v = v[field]
    return f"{v:,}" if isinstance(v, int) else str(v)


def render():
    sections = re.sub(
        r"\{([a-zA-Z0-9_.]+)\}", value, (ROOT / "report.md").read_text()
    ).split("# ")[1:]
    rect(0, 0, W, H, NAVY)
    rect(52, 70, 53, 6, GOLD)
    draw(52, 111, "ENSIA     /     MEDICAL INFORMATION RETRIEVAL", 11, "Bold", WHITE)
    draw(49, 235, "MedQuery", 56, "Bold", WHITE)
    draw(52, 287, "A multilingual medical corpus", 26, "Book", WHITE)
    draw(52, 326, "for research in Algeria", 26, "Book", WHITE)
    draw(
        52,
        397,
        "Evidence quality, retrieval and reproducible use",
        15,
        "Body",
        "#C5E6E3",
    )
    for i, (n, label) in enumerate(
        [
            ("481", "PDF assets"),
            ("40,378", "passages"),
            (f"{stats['outcome']['research']:,}", "distinct search hits"),
        ]
    ):
        x = 52 + i * 166
        rect(x, 535, 148, 2, TEAL)
        draw(x, 580, n, 25, "Bold", WHITE)
        draw(x, 605, label, 10, "Body", WHITE)
    draw(
        52,
        771,
        "CORPUS REPORT     /     R1                                         DECEMBER 2026",
        11,
        "Bold",
        WHITE,
    )
    c.showPage()
    frame(2)
    draw(52, 100, "Contents", 26, "Book", NAVY)
    for i, s in enumerate(sections):
        y = 150 + 30 * i
        draw(52, y, f"{i+1:02}", 11, "Bold", TEAL)
        draw(94, y, s.splitlines()[0], 12, "Body")
        draw(540, y, str(i + 3), 11, "Bold", NAVY, True)
    paragraph(
        "Reading guide    •    Counts refer to the complete R1 snapshot. An asset is one source file. A passage is a chunk. A search hit is the canonical representative of an eligible exact-text group. No outcome is a clinical approval.",
        y + 58,
    )
    c.showPage()
    for i, sec in enumerate(sections):
        title, body = sec.strip().split("\n", 1)
        frame(i + 3)
        c.bookmarkPage(str(i))
        c.addOutlineEntry(title, str(i))
        draw(52, 88, f"{i+1:02}", 14, "Bold", TEAL)
        draw(94, 89, title, 21, "Book", NAVY)
        y = 129
        for block in body.strip().split("\n\n"):
            l = block.splitlines()
            if l[0] == "TABLE":
                y = table(l[1:], y)
            elif l[0] == "CHART":
                y = chart(l[1:], y)
            elif l[0] == "FLOW":
                y = diagram(l[1:], y)
            elif block.startswith("> "):
                y = paragraph(block[2:], y, "Body", 9.1, MUTED)
            elif block.startswith("**"):
                y = paragraph(block[2:], y + 5, "Bold", 12.1, TEAL) - 3
            elif block.startswith("    "):
                for line in l:
                    draw(52, y, line.strip(), 9, "Mono", TEAL)
                    y += 15
                y += 10
            else:
                y = paragraph(block, y)
        print(i + 1, round(y))
        if y > 793:
            raise ValueError(title)
        c.showPage()
    c.save()


if __name__ == "__main__":
    stats = json.loads((ROOT / "measurements.json").read_text())
    c = Canvas(str(ROOT / "FINAL_CORPUS_REPORT.pdf"), pagesize=A4, invariant=True)
    c.setTitle("MedQuery | Final corpus report R1")
    c.setAuthor("MedQuery research project")
    render()
