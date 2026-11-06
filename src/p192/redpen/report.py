"""Split an investigation report into numbered paragraphs, each tagged with its section.

Input is plain text or Markdown. Sections come from Markdown headings ("## Root cause") or
form-style labels ("Root cause: Human error."). Paragraph numbers are what flags cite.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# Checked in order: the first canonical section whose phrases appear in a heading wins.
SECTION_SYNONYMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("effectiveness", ("effectiveness",)),
    ("root_cause", ("root cause", "probable cause", "assignable cause", "cause analysis")),
    ("impact", ("impact", "risk assessment", "batch evaluation")),
    ("capa", ("capa", "corrective", "preventive", "action plan")),
    ("conclusion", ("conclusion", "closure", "final disposition")),
    ("investigation", ("investigation", "analysis", "phase i", "phase ii", "findings")),
    ("description", ("description", "event", "summary", "background")),
)

_HEADING_RE = re.compile(r"^#{1,6}\s+(?P<title>.+?)\s*#*\s*$")
_LABEL_RE = re.compile(r"^(?P<label>[A-Za-z][A-Za-z /&()-]{2,40}):\s*(?P<rest>.*)$")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d{1,3}[.)])\s+")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def canonical_section(heading: str) -> str | None:
    lowered = heading.lower()
    for name, phrases in SECTION_SYNONYMS:
        if any(phrase in lowered for phrase in phrases):
            return name
    return None


@dataclass(frozen=True)
class Paragraph:
    number: int  # 1-based, in reading order
    section: str  # canonical name, or the heading text lowercased, or "" before any heading
    text: str


@dataclass(frozen=True)
class Report:
    doc_id: str
    paragraphs: tuple[Paragraph, ...]

    def section(self, name: str) -> list[Paragraph]:
        return [p for p in self.paragraphs if p.section == name]

    def has_section(self, name: str) -> bool:
        return bool(self.section(name))

    def matching(
        self, pattern: re.Pattern[str], sections: tuple[str, ...] | None = None
    ) -> list[Paragraph]:
        return [
            p
            for p in self.paragraphs
            if (sections is None or p.section in sections) and pattern.search(p.text)
        ]


def parse_report(text: str, doc_id: str) -> Report:
    paragraphs: list[Paragraph] = []
    section = ""
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            paragraphs.append(Paragraph(len(paragraphs) + 1, section, " ".join(buffer)))
            buffer.clear()

    for raw in _COMMENT_RE.sub("", text).splitlines():
        line = raw.strip()
        heading = _HEADING_RE.match(line)
        label = _LABEL_RE.match(line)
        if not line:
            flush()
        elif heading:
            flush()
            title = heading.group("title")
            section = canonical_section(title) or title.lower()
        elif label and canonical_section(label.group("label")):
            flush()
            section = canonical_section(label.group("label")) or ""
            if label.group("rest"):
                buffer.append(label.group("rest"))
        elif _LIST_ITEM_RE.match(line):
            flush()
            buffer.append(_LIST_ITEM_RE.sub("", line))
            flush()
        else:
            buffer.append(line)
    flush()
    return Report(doc_id=doc_id, paragraphs=tuple(paragraphs))


def load_report(path: Path) -> Report:
    return parse_report(path.read_text(encoding="utf-8"), doc_id=path.name)
