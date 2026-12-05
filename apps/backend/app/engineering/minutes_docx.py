"""Meeting minutes as a Word document (12.17): the same layout every time.

A4, Calibri 10.5 pt, 2 cm margins.
- "MEETING MINUTES" over the meeting's title.
- The details table: project, date, time, location, chair, minutes by, attendees, apologies.
- 1 Summary, 2 Discussion (2.1, 2.2… with their points and decisions), 3 Actions (No., action, responsible, due, status,
  the heading row repeated on each page), 4 Next meeting.
- The page number in the footer, with "Minutes prepared from the meeting transcript; check before issuing."
"""

from __future__ import annotations

import io
from datetime import date
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

NAVY = RGBColor(0x1F, 0x3A, 0x5F)
GREY = RGBColor(0x59, 0x59, 0x59)
LABEL_FILL = "E8EEF5"
HEAD_FILL = "1F3A5F"
FONT = "Calibri"


def _shade(cell, fill: str) -> None:  # noqa: ANN001
    pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pr.append(shd)


def _repeat_header(row) -> None:  # noqa: ANN001
    pr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    pr.append(el)


def _field(paragraph, code: str) -> None:  # noqa: ANN001
    """A Word field (PAGE, NUMPAGES), filled in when the document opens."""
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, code), ("separate", None), (None, "1"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        elif text == code:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = f" {code} "
        else:
            el = OxmlElement("w:t")
            el.text = text
        run._r.append(el)


def _fix_widths(table, widths) -> None:  # noqa: ANN001
    """Fixed column widths across the page (Word otherwise squeezes columns to their text)."""
    table.autofit = False
    tbl = table._tbl
    pr = tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    pr.append(layout)
    total = OxmlElement("w:tblW")
    total.set(qn("w:w"), str(int(sum(w for w in widths) / 635)))  # EMU to twentieths of a point
    total.set(qn("w:type"), "dxa")
    for old in pr.findall(qn("w:tblW")):
        pr.remove(old)
    pr.append(total)
    grid = tbl.tblGrid
    for col, w in zip(grid.findall(qn("w:gridCol")), widths):
        col.set(qn("w:w"), str(int(w / 635)))
    for row in table.rows:
        for cell, w in zip(row.cells, widths):
            cell.width = w


def _cell_text(cell, text: str, bold: bool = False, colour: RGBColor | None = None, size: float = 10) -> None:  # noqa: ANN001
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    if colour is not None:
        run.font.color.rgb = colour


def _heading(doc, text: str) -> None:  # noqa: ANN001
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(12.5)
    r.font.color.rgb = NAVY


def _nice_date(value: str) -> str:
    try:
        return date.fromisoformat(value).strftime("%A %-d %B %Y")
    except (TypeError, ValueError):
        return value or ""


def build(meta: dict[str, Any], minutes: dict[str, Any]) -> bytes:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Cm(2.0))
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(3)
    for name in ("List Bullet",):
        doc.styles[name].font.name = FONT
        doc.styles[name].font.size = Pt(10.5)

    # the footer: why it exists, and the page number
    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = foot.add_run(f"{meta.get('title') or 'Meeting'} minutes · Minutes prepared from the meeting transcript; check before issuing.    Page ")
    r.font.size = Pt(8)
    r.font.color.rgb = GREY
    _field(foot, "PAGE")
    r = foot.add_run(" of ")
    r.font.size = Pt(8)
    r.font.color.rgb = GREY
    _field(foot, "NUMPAGES")

    # the title
    label = doc.add_paragraph()
    label.paragraph_format.space_after = Pt(0)
    lr = label.add_run("MEETING MINUTES")
    lr.bold = True
    lr.font.size = Pt(9)
    lr.font.color.rgb = GREY
    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(8)
    tr = title.add_run(meta.get("title") or "Meeting")
    tr.bold = True
    tr.font.size = Pt(18)
    tr.font.color.rgb = NAVY

    # the details
    rows = [("Project", meta.get("project") or ""), ("Date", _nice_date(meta.get("date") or "")), ("Time", meta.get("time") or ""),
            ("Location", meta.get("location") or ""), ("Chair", meta.get("chair") or ""), ("Minutes by", meta.get("minute_taker") or ""),
            ("Attendees", ", ".join(meta.get("attendees") or [])), ("Apologies", ", ".join(meta.get("apologies") or []) or "Nil")]
    table = doc.add_table(rows=len(rows), cols=2)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    _fix_widths(table, (Cm(3.4), Cm(13.6)))
    for row, (k, v) in zip(table.rows, rows):
        _shade(row.cells[0], LABEL_FILL)
        _cell_text(row.cells[0], k, bold=True, colour=NAVY)
        _cell_text(row.cells[1], v)

    # 1 summary
    _heading(doc, "1  Summary")
    doc.add_paragraph(minutes.get("summary") or "")

    # 2 discussion
    _heading(doc, "2  Discussion")
    items = minutes.get("items") or []
    if not items:
        doc.add_paragraph("Nil.")
    for i, it in enumerate(items, 1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.keep_with_next = True
        hr = p.add_run(f"2.{i}  {it.get('heading') or ''}")
        hr.bold = True
        for point in it.get("points") or []:
            doc.add_paragraph(point, style="List Bullet")
        for d in it.get("decisions") or []:
            dp = doc.add_paragraph(style="List Bullet")
            dr = dp.add_run("Decision: ")
            dr.bold = True
            dp.add_run(d)

    # 3 actions
    _heading(doc, "3  Actions")
    actions = minutes.get("actions") or []
    at = doc.add_table(rows=1, cols=5)
    at.style = "Table Grid"
    widths = (Cm(1.1), Cm(9.3), Cm(2.9), Cm(2.2), Cm(1.5))
    for cell, text in zip(at.rows[0].cells, ("No.", "Action", "Responsible", "Due", "Status")):
        _shade(cell, HEAD_FILL)
        _cell_text(cell, text, bold=True, colour=RGBColor(0xFF, 0xFF, 0xFF))
    _repeat_header(at.rows[0])
    if not actions:
        row = at.add_row()
        _cell_text(row.cells[1], "No actions.")
    for _ in actions:
        at.add_row()
    _fix_widths(at, widths)
    for i, a in enumerate(actions, 1):
        row = at.rows[i]
        for cell, text in zip(row.cells, (str(i), a.get("action") or "", a.get("owner") or "TBC", a.get("due") or "", a.get("status") or "Open")):
            _cell_text(cell, text)

    # 4 next meeting
    _heading(doc, "4  Next meeting")
    doc.add_paragraph(minutes.get("next_meeting") or "To be confirmed.")

    core = doc.core_properties
    core.title = f"{meta.get('title') or 'Meeting'} minutes"
    core.subject = meta.get("project") or ""
    core.author = meta.get("minute_taker") or "SirisOS"

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def filename(meta: dict[str, Any]) -> str:
    import re

    when = (meta.get("date") or "")[:10]
    name = re.sub(r"[^\w .-]+", "", meta.get("title") or "Meeting").strip()[:80] or "Meeting"
    return f"{when + ' ' if when else ''}{name} minutes.docx"
