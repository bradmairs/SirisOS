"""Reading a register spreadsheet (NEXT_VERSION): every sheet, column and picture, however it's laid out.

Nothing is dropped without saying so. A sheet or heading that isn't known comes through under its own name; a row that isn't
an entry (a caption under a picture, say) and a picture are handed back to be put where they belong; and what can't be
read at all (comments, a formula with no saved answer) is counted in `warnings`.

Pictures are read from the file itself, not through openpyxl, which needs an image library to see them.
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any
from xml.etree import ElementTree

MAX_BYTES = 40 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024
MAX_ROWS, MAX_COLUMNS, MAX_SHEETS, MAX_PICTURES = 5000, 60, 30, 400
TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp"}
_NUMBER = re.compile(r"^(#|no\.?|number|id|ref\.?)$", re.I)


class Unreadable(ValueError):
    """The file can't be read; the message says why."""


@dataclass
class Row:
    row: int
    number: str
    values: dict[int, str]


@dataclass
class Picture:
    data: bytes
    ext: str
    row: int | None = None      # the row its top left corner is on

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass
class Sheet:
    title: str
    headings: dict[int, str] = field(default_factory=dict)    # by column; one with things under it and no heading is "Column J"
    rows: list[Row] = field(default_factory=list)
    other: list[tuple[int, str]] = field(default_factory=list)  # rows that aren't entries, with what they say
    empty: int = 0                                             # numbered, with nothing else
    pictures: list[Picture] = field(default_factory=list)


@dataclass
class Book:
    sheets: list[Sheet]
    loose: list[Picture]        # in the file, on no sheet that says where
    warnings: list[str]


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return "\n".join(line.strip() for line in str(value).replace("\xa0", " ").replace("\r", "").strip().split("\n"))


def heading(value: Any) -> str:
    return re.sub(r"\s+", " ", _text(value))


def _header_row(rows: list[list[str]]) -> int | None:
    """The first of the top rows with at least three short, different headings."""
    for i, row in enumerate(rows[:15]):
        said = [heading(v) for v in row if heading(v)]
        if len(said) >= 3 and len(set(said)) >= 3 and all(len(s) <= 60 for s in said) and not all(re.fullmatch(r"[\d.\-/]+", s) for s in said):
            return i
    return None


def _column(n: int) -> str:
    out = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        out = chr(65 + rest) + out
    return out


def read(raw: bytes) -> Book:
    if len(raw) > MAX_BYTES:
        raise Unreadable("That file is over 40 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise Unreadable("That file is too big to open here.")
            if "xl/workbook.xml" not in z.namelist():
                raise Unreadable("That isn't an Excel workbook (.xlsx).")
            pictures, loose = _pictures(z)
    except zipfile.BadZipFile:
        raise Unreadable("That isn't an Excel workbook (.xlsx). An older .xls has to be saved as .xlsx first.") from None
    except ElementTree.ParseError:
        raise Unreadable("That workbook is damaged. Open it in Excel, save it, and try again.") from None
    from openpyxl import load_workbook

    try:
        book, formulas = load_workbook(io.BytesIO(raw), data_only=True), load_workbook(io.BytesIO(raw))
    except Exception:  # noqa: BLE001 - whatever openpyxl won't open
        raise Unreadable("That workbook couldn't be opened. Open it in Excel, save it as .xlsx, and try again.") from None
    warnings: list[str] = []
    sheets: list[Sheet] = []
    if len(book.worksheets) > MAX_SHEETS:
        warnings.append(f"Only the first {MAX_SHEETS} sheets were read.")
    for ws in book.worksheets[:MAX_SHEETS]:
        sheet = _sheet(ws, formulas[ws.title], warnings)
        sheet.pictures = pictures.pop(ws.title, [])
        if sheet.rows or sheet.other or sheet.pictures or sheet.headings:
            sheets.append(sheet)
    for left in pictures.values():
        loose += left
    return Book(sheets, loose, warnings)


def _sheet(ws: Any, formulas: Any, warnings: list[str]) -> Sheet:
    out = Sheet(heading(ws.title))
    if (ws.max_row or 0) > MAX_ROWS or (ws.max_column or 0) > MAX_COLUMNS:
        # Formatting can run to the last row of Excel: only say so when something's written out there.
        if any(c.value is not None for r in ws.iter_rows(min_row=MAX_ROWS + 1, max_row=min(ws.max_row, MAX_ROWS + 2000), max_col=MAX_COLUMNS) for c in r):
            warnings.append(f"{out.title}: only the first {MAX_ROWS} rows were read.")
        if any(c.value is not None for r in ws.iter_rows(max_row=min(ws.max_row, MAX_ROWS), min_col=MAX_COLUMNS + 1, max_col=min(ws.max_column, MAX_COLUMNS + 100)) for c in r):
            warnings.append(f"{out.title}: only the first {MAX_COLUMNS} columns were read.")
    cells = list(ws.iter_rows(max_row=min(ws.max_row or 1, MAX_ROWS), max_col=min(ws.max_column or 1, MAX_COLUMNS)))
    rows = [[_text(c.value) for c in r] for r in cells]
    comments = sum(1 for r in cells for c in r if getattr(c, "comment", None))
    if comments:
        warnings.append(f"{out.title}: {comments} comment{'s' if comments != 1 else ''} on cells can't be brought in.")
    top = _header_row(rows)
    if top is None:
        out.other = [(i + 1, " · ".join(v for v in r if v)) for i, r in enumerate(rows) if any(r)]
        return out
    out.other = [(i + 1, " · ".join(v for v in r if v)) for i, r in enumerate(rows[:top]) if any(r)]
    number = next((i for i, v in enumerate(rows[top]) if _NUMBER.match(heading(v))), None)
    used: dict[str, int] = {}
    for i, v in enumerate(rows[top]):
        if i == number:
            continue
        name = heading(v)
        if not name and any(i < len(r) and r[i] for r in rows[top + 1:]):
            name = f"Column {_column(i)}"
        if name:
            used[name.lower()] = used.get(name.lower(), 0) + 1
            out.headings[i] = name if used[name.lower()] == 1 else f"{name} ({used[name.lower()]})"
    unsaved = 0
    for i, r in enumerate(rows[top + 1:], start=top + 2):
        counted = r[number] if number is not None else ""
        values = {c: r[c] for c in out.headings if r[c]}
        for c in out.headings:
            unsaved += not r[c] and str(formulas.cell(row=i, column=c + 1).value or "").startswith("=")
        if not values:
            out.empty += bool(counted)
        elif len(values) == 1 and number is not None and not counted:
            out.other.append((i, next(iter(values.values()))))   # no number and one thing written: a caption or a note
        else:
            out.rows.append(Row(i, counted, values))
    if unsaved:
        warnings.append(f"{out.title}: {unsaved} formula{'s have' if unsaved != 1 else ' has'} no saved answer, so {'they' if unsaved != 1 else 'it'} came in empty. Open the file in Excel and save it to fix that.")
    return out


# -- pictures ----------------------------------------------------------------------------------------------------------

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attr(el: ElementTree.Element, name: str) -> str | None:
    return next((v for k, v in el.attrib.items() if _local(k) == name), None)


def _xml(z: zipfile.ZipFile, path: str) -> ElementTree.Element:
    raw = z.read(path)
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw:   # never in a workbook Excel wrote
        raise Unreadable("That workbook has something in it that isn't safe to open.")
    return ElementTree.fromstring(raw)


def _rels(z: zipfile.ZipFile, path: str) -> dict[str, str]:
    where = f"{posixpath.dirname(path)}/_rels/{posixpath.basename(path)}.rels"
    if where not in z.namelist():
        return {}
    out = {}
    for rel in _xml(z, where):
        target = rel.get("Target", "")
        if rel.get("TargetMode") != "External" and rel.get("Id"):
            out[rel.get("Id", "")] = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
    return out


def _pictures(z: zipfile.ZipFile) -> tuple[dict[str, list[Picture]], list[Picture]]:
    """Each sheet's pictures with the row they start on, and any the file holds that no sheet places (one put inside a cell)."""
    names, seen = set(z.namelist()), set()
    links = _rels(z, "xl/workbook.xml")
    found: dict[str, list[Picture]] = {}
    count = 0

    def picture(path: str, row: int | None) -> Picture:
        return Picture(z.read(path), posixpath.splitext(path)[1].lstrip(".").lower(), row)

    for el in _xml(z, "xl/workbook.xml").iter():
        if _local(el.tag) != "sheet":
            continue
        path = links.get(_attr(el, "id") or "", "")
        if path not in names:
            continue
        for drawing in _rels(z, path).values():
            if "/drawings/drawing" not in drawing or drawing not in names:
                continue
            media = _rels(z, drawing)
            for anchor in _xml(z, drawing):
                start = next((x for x in anchor if _local(x.tag) == "from"), None)
                row = next((int(x.text or 0) + 1 for x in start if _local(x.tag) == "row"), None) if start is not None else None
                for blip in anchor.iter():
                    target = media.get(_attr(blip, "embed") or "", "") if _local(blip.tag) == "blip" else ""
                    if target in names and count < MAX_PICTURES:
                        count += 1
                        seen.add(target)
                        found.setdefault(el.get("name", ""), []).append(picture(target, row))
    loose = [picture(n, None) for n in sorted(names - seen) if n.startswith("xl/media/") and not n.endswith("/")][:MAX_PICTURES]
    return found, loose
