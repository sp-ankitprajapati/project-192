"""FDA's yearly "Inspection Observations" spreadsheets: Form 483 observations counted nationally.

Each program-area tab (Drugs, Devices, ...) has one row per observation type that FDA's
electronic inspection tools offer ("Cite ID"): its rule ("Reference Number"), a short and a long
description, and how many times it was cited on Form 483s in the fiscal year ("Frequency"). The
counts are national totals, not per plant, and FDA says they leave out manually prepared 483s.
The "Summary" tab gives how many 483s each program area issued from the system.

Checked on the FY2021-FY2025 files (atlas run 42204150508, branch atlas/run-6).
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass

from p192.atlas.cfr import find_cfr_citations
from p192.common.xlsx import Sheet

OBSERVATIONS_PAGE = (
    "https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/"
    "inspection-references/inspection-observations"
)
# Header names in the program-area tabs, matched case-insensitively ("Cite ID" or "Cite Id").
_COLUMNS = {
    "program_area": "citation program area",
    "cite_id": "cite id",
    "reference": "reference number",
    "short_description": "short description",
    "long_description": "long description",
    "frequency": "frequency",
}
_WINDOW_RE = re.compile(r"Inspections ending (?:between )?(\S+) and (\S+)")
# Most links are relative; FY2024's was absolute on 2026-11-06.
_FILE_LINK_RE = re.compile(
    r'<a[^>]+href="(?P<href>(?:https?://www\.fda\.gov)?/media/\d+/download[^"]*)"[^>]*>'
    r"\s*FY\s*(?P<year>\d{4})\s+Excel File",
    re.IGNORECASE,
)


class ObservationFormatError(Exception):
    """The workbook does not have the layout we checked."""


@dataclass(frozen=True)
class Observation:
    cite_id: str
    reference: str  # "21 CFR 211.192" or "FDCA 501(a)(2)(A)", whitespace normalised
    section: str | None  # "211.192" for 21 CFR references, else None
    short_description: str
    long_description: str
    frequency: int
    rank: int  # 1 = most cited in its tab that year; ties share a rank


@dataclass(frozen=True)
class ObservationYear:
    fiscal_year: int
    program_area: str
    inspections_window: str | None  # "10/1/2024 to 9/30/2025", from the Summary tab
    form_483s_issued: int | None  # this program area's 483s in FDA's system
    observations: tuple[Observation, ...]  # most cited first

    @property
    def times_cited(self) -> int:
        return sum(o.frequency for o in self.observations)

    def for_section(self, section: str) -> tuple[Observation, ...]:
        return tuple(o for o in self.observations if o.section == section)

    def by_cite_id(self, cite_id: str) -> Observation | None:
        return next((o for o in self.observations if o.cite_id == cite_id), None)


def parse_observation_year(
    sheets: list[Sheet], fiscal_year: int, program_area: str = "Drugs"
) -> ObservationYear:
    tab = _tab(sheets, program_area)
    rows = tab.nonempty_rows()
    if not rows:
        raise ObservationFormatError(f"tab {tab.name!r} is empty")
    header = [cell.strip().lower() for cell in rows[0]]
    try:
        columns = {key: header.index(name) for key, name in _COLUMNS.items()}
    except ValueError as err:
        raise ObservationFormatError(f"tab {tab.name!r}: header {rows[0]} ({err})") from err

    raw = []
    for row in rows[1:]:
        cells = list(row) + [""] * (len(header) - len(row))
        frequency = cells[columns["frequency"]].strip()
        if not frequency.isdigit():
            continue  # notes or totals under the table
        reference = " ".join(cells[columns["reference"]].split())
        citations = find_cfr_citations(reference)
        raw.append(
            (
                cells[columns["cite_id"]].strip(),
                reference,
                citations[0].section_key if citations else None,
                " ".join(cells[columns["short_description"]].split()),
                " ".join(cells[columns["long_description"]].split()),
                int(frequency),
            )
        )
    frequencies = [item[-1] for item in raw]
    observations = tuple(
        Observation(*item, rank=1 + sum(f > item[-1] for f in frequencies))
        for item in sorted(raw, key=lambda item: (-item[-1], item[0]))
    )
    window, issued = _summary(sheets, program_area)
    return ObservationYear(fiscal_year, program_area, window, issued, observations)


def observation_file_links(html: str, base_url: str = OBSERVATIONS_PAGE) -> dict[int, str]:
    """Fiscal year -> spreadsheet URL, from the Inspection Observations page's link list."""
    links = {}
    for match in _FILE_LINK_RE.finditer(html):
        links[int(match["year"])] = urllib.parse.urljoin(base_url, match["href"])
    return links


def _tab(sheets: list[Sheet], program_area: str) -> Sheet:
    for sheet in sheets:
        if sheet.name.strip().lower() == program_area.lower():
            return sheet
    names = [sheet.name for sheet in sheets]
    raise ObservationFormatError(f"no {program_area!r} tab; tabs are {names}")


def _summary(sheets: list[Sheet], program_area: str) -> tuple[str | None, int | None]:
    """Inspection window and 483s issued, wherever the Summary tab puts them (layouts vary)."""
    summary = next((s for s in sheets if s.name.strip().lower() == "summary"), None)
    if summary is None:
        return None, None
    window, issued = None, None
    for row in summary.rows:
        cells = [cell.strip() for cell in row]
        for i, cell in enumerate(cells):
            if window is None and (match := _WINDOW_RE.search(cell)):
                window = f"{match[1]} to {match[2]}"
            if issued is None and cell.lower() == program_area.lower():
                after = [c for c in cells[i + 1 :] if c]
                if after and after[0].isdigit():
                    issued = int(after[0])
    return window, issued
