"""Read .xlsx workbooks with the standard library: an .xlsx file is a zip of XML parts.

Enough for the spreadsheets FDA publishes: sheet names, shared and inline strings, numbers and
booleans as text. Formulas are not evaluated (their cached values are read) and styles are
ignored, so dates stay Excel serial numbers.
"""

from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_DOC_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")
MAX_PART_BYTES = 100 * 1024 * 1024  # refuse parts that unpack to more than this


class XlsxError(Exception):
    """The file is not a workbook we can read."""


@dataclass(frozen=True)
class Sheet:
    name: str
    rows: tuple[tuple[str, ...], ...]  # cell text by column; "" for empty cells

    def nonempty_rows(self) -> list[tuple[str, ...]]:
        return [row for row in self.rows if any(cell.strip() for cell in row)]


def read_xlsx(path: Path | str) -> list[Sheet]:
    """Every sheet of the workbook, in workbook order."""
    try:
        with zipfile.ZipFile(path) as archive:
            shared = _shared_strings(archive)
            return [
                Sheet(name, _rows(_part(archive, part), shared))
                for name, part in _sheet_parts(archive)
            ]
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as err:
        raise XlsxError(f"{path}: not a readable .xlsx workbook ({err})") from err


def column_index(letters: str) -> int:
    """0-based index of a column name: A -> 0, Z -> 25, AA -> 26."""
    index = 0
    for letter in letters:
        index = index * 26 + (ord(letter) - ord("A") + 1)
    return index - 1


def _part(archive: zipfile.ZipFile, name: str) -> bytes:
    if archive.getinfo(name).file_size > MAX_PART_BYTES:
        raise XlsxError(f"{name} unpacks to more than {MAX_PART_BYTES:,} bytes")
    return archive.read(name)


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(_part(archive, "xl/sharedStrings.xml"))
    return [_string_item(item) for item in root.findall(f"{_MAIN}si")]


def _string_item(item: ET.Element) -> str:
    """Plain text of a string item: its <t>, or the <t> of each rich-text run (not phonetics)."""
    parts = []
    for child in item:
        if child.tag == f"{_MAIN}t":
            parts.append(child.text or "")
        elif child.tag == f"{_MAIN}r":
            parts.extend(t.text or "" for t in child.findall(f"{_MAIN}t"))
    return "".join(parts)


def _sheet_parts(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    rels = ET.fromstring(_part(archive, "xl/_rels/workbook.xml.rels"))
    targets = {
        rel.get("Id"): rel.get("Target", "") for rel in rels.findall(f"{_PKG_REL}Relationship")
    }
    workbook = ET.fromstring(_part(archive, "xl/workbook.xml"))
    parts = []
    for sheet in workbook.iter(f"{_MAIN}sheet"):
        target = targets[sheet.get(f"{_DOC_REL}id")]
        path = target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
        parts.append((sheet.get("name", ""), posixpath.normpath(path)))
    return parts


def _rows(xml: bytes, shared: list[str]) -> tuple[tuple[str, ...], ...]:
    rows = []
    for row in ET.fromstring(xml).iter(f"{_MAIN}row"):
        cells: dict[int, str] = {}
        for position, cell in enumerate(row.findall(f"{_MAIN}c")):
            ref = _CELL_REF_RE.match(cell.get("r", ""))
            column = column_index(ref.group(1)) if ref else position
            cells[column] = _cell_text(cell, shared)
        width = max(cells) + 1 if cells else 0
        rows.append(tuple(cells.get(i, "") for i in range(width)))
    return tuple(rows)


def _cell_text(cell: ET.Element, shared: list[str]) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        inline = cell.find(f"{_MAIN}is")
        return _string_item(inline) if inline is not None else ""
    value = cell.find(f"{_MAIN}v")
    text = value.text if value is not None and value.text is not None else ""
    if kind == "s":
        return shared[int(text)] if text else ""
    if kind == "b":
        return "TRUE" if text == "1" else "FALSE"
    return text
