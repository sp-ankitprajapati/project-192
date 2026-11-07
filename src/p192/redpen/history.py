"""A plant's own FDA history for red pen: the Form 483 citations and warning letters the atlas
holds for one FEI (decision 0007).

The report stays de-identified: the person running red pen names the plant by its FEI, FDA's
public facility number. The history is read from atlas files on disk (a folder holding the
atlas's `sites.jsonl`, `form483_citations.jsonl` and `form483_citations.meta.json`, such as
`india/` on the `atlas-data` branch); nothing is downloaded.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from p192.redpen.form483 import CHECK_OBSERVATIONS

SITES_FILE = "sites.jsonl"
CITATIONS_FILE = "form483_citations.jsonl"
CITATIONS_META = "form483_citations.meta.json"
# Every check linked to a Form 483 observation rests on this section (form483.CHECK_OBSERVATIONS).
SECTION = "211.192"


class HistoryError(Exception):
    """The atlas folder cannot be read."""


@dataclass(frozen=True)
class HistoryCitation:
    cite_id: str
    reference: str
    section: str | None
    short_description: str


@dataclass(frozen=True)
class HistoryInspection:
    inspection_id: str
    end_date: str | None
    citations: tuple[HistoryCitation, ...]

    def cites(self, cite_id: str) -> HistoryCitation | None:
        return next((c for c in self.citations if c.cite_id == cite_id), None)

    def cites_section(self, section: str) -> bool:
        return any(c.section == section for c in self.citations)


@dataclass(frozen=True)
class HistoryLetter:
    url: str
    date: str | None
    violation_sections: tuple[str, ...]


@dataclass(frozen=True)
class PlantHistory:
    fei: str
    found: bool  # False when the atlas holds nothing for this FEI
    companies: tuple[str, ...]
    place: str | None
    inspections: tuple[HistoryInspection, ...]  # newest first
    letters: tuple[HistoryLetter, ...]  # newest first
    citations_scope: str | None  # from the metadata file, None when it is missing
    caveat: str | None  # FDA's own caveat about its citation data
    caveat_source: str | None
    city: str | None = None  # as FDA's citations give it, newest inspection first
    state: str | None = None  # the Indian state the atlas resolved, None when it did not

    def inspections_citing(self, cite_id: str) -> tuple[HistoryInspection, ...]:
        return tuple(i for i in self.inspections if i.cites(cite_id))

    def inspections_citing_section(self, section: str) -> tuple[HistoryInspection, ...]:
        return tuple(i for i in self.inspections if i.cites_section(section))

    def letters_citing_section(self, section: str) -> tuple[HistoryLetter, ...]:
        return tuple(letter for letter in self.letters if section in letter.violation_sections)


def load_history(atlas_dir: Path, fei: str) -> PlantHistory:
    """The plant's history from the atlas files in `atlas_dir`; `found` says if there is any."""
    fei = fei.strip()
    sites_path, citations_path = atlas_dir / SITES_FILE, atlas_dir / CITATIONS_FILE
    if not sites_path.is_file() and not citations_path.is_file():
        raise HistoryError(f"{atlas_dir} has neither {SITES_FILE} nor {CITATIONS_FILE}")
    profile = next((row for row in _rows(sites_path) if row.get("key") == f"FEI {fei}"), None)
    rows = [row for row in _rows(citations_path) if str(row.get("fei")) == fei]
    meta = _meta(atlas_dir / CITATIONS_META)
    letters = tuple(
        HistoryLetter(
            url=letter["url"],
            date=letter.get("letter_issue_date"),
            violation_sections=tuple(letter.get("violation_sections") or ()),
        )
        for letter in (profile or {}).get("letters", [])
    )
    companies = tuple((profile or {}).get("companies") or ()) or tuple(
        dict.fromkeys(row["firm"] for row in rows if row.get("firm"))
    )
    place = None
    if profile:
        place = profile.get("indian_state") or profile.get("city") or profile.get("country")
    elif rows:
        place = rows[0].get("city") or rows[0].get("country")
    newest = max(rows, key=lambda row: row.get("inspection_end_date") or "", default={})
    return PlantHistory(
        fei=fei,
        found=bool(profile or rows),
        companies=companies,
        place=place,
        inspections=_inspections(rows),
        letters=tuple(sorted(letters, key=lambda letter: letter.date or "", reverse=True)),
        citations_scope=meta.get("scope"),
        caveat=meta.get("caveat"),
        caveat_source=meta.get("caveat_source"),
        city=(profile or {}).get("city") or newest.get("city"),
        state=(profile or {}).get("indian_state"),
    )


def summary_lines(history: PlantHistory, atlas_dir: Path) -> list[str]:
    """What red pen says about the plant once, under the report's first line."""
    head = f"Plant history for FEI {history.fei} (given with --fei)"
    scope = history.citations_scope or (
        f"scope unknown: {atlas_dir} has no {CITATIONS_META}, see the atlas run log"
    )
    if not history.found:
        return [
            f"{head}: nothing in the atlas. That is not a clean record. Form 483 data: {scope}.",
            *_caveat(history),
        ]
    name = ", ".join(
        x for x in (history.companies[:1] + ((history.place,) if history.place else ()))
    )
    inspections = len(history.inspections)
    latest = f" (latest ending {history.inspections[0].end_date})" if inspections else ""
    letters = len(history.letters)
    latest_letter = f" (latest {history.letters[0].date})" if letters else ""
    return [
        f"{head}: {name}. {inspections} {_plural(inspections, 'inspection')} with a Form 483 in "
        f"the atlas{latest}; {letters} warning {_plural(letters, 'letter')}{latest_letter}.",
        f"  Form 483 data: {scope}.",
        *_caveat(history),
    ]


def flag_lines(check_id: str, history: PlantHistory) -> list[str]:
    """For a flag: has FDA already cited this plant for the same thing?"""
    link = CHECK_OBSERVATIONS.get(check_id)
    if link is None or not history.found:
        return []
    who = f"This plant (FEI {history.fei})"
    total = len(history.inspections)
    lines = []
    same = history.inspections_citing(link.cite_id)
    if same:
        cite = same[0].cites(link.cite_id)
        name = f'cite {link.cite_id} "{cite.short_description}" ({cite.reference})'
        latest = f"latest ending {same[0].end_date} (inspection {same[0].inspection_id})"
        lines.append(
            f"  {who}: FDA cited the same observation, {name}, on the 483s of {len(same)} "
            f"of its {total} {_plural(total, 'inspection')} in the atlas; {latest}."
        )
    elif related := history.inspections_citing_section(SECTION):
        lines.append(
            f"  {who}: not this observation, but 21 CFR {SECTION} on the 483s of {len(related)} of "
            f"its {total} {_plural(total, 'inspection')} in the atlas; latest ending "
            f"{related[0].end_date} (inspection {related[0].inspection_id})."
        )
    elif total:
        lines.append(
            f"  {who}: none of its {total} {_plural(total, 'inspection')} in the atlas has a 483 "
            f"citing 21 CFR {SECTION}."
        )
    letters = history.letters_citing_section(SECTION)
    if letters:
        lines.append(
            f"  {who}: 21 CFR {SECTION} heads a violation in {len(letters)} of its "
            f"{len(history.letters)} warning {_plural(len(history.letters), 'letter')}; latest "
            f"{letters[0].date}: {letters[0].url}"
        )
    return lines


def flag_json(check_id: str, history: PlantHistory) -> dict[str, Any] | None:
    link = CHECK_OBSERVATIONS.get(check_id)
    if link is None or not history.found:
        return None
    return {
        "cite_id": link.cite_id,
        "inspections_citing_cite": [
            i.inspection_id for i in history.inspections_citing(link.cite_id)
        ],
        "inspections_citing_section": [
            i.inspection_id for i in history.inspections_citing_section(SECTION)
        ],
        "letters_citing_section": [
            letter.url for letter in history.letters_citing_section(SECTION)
        ],
        "section": SECTION,
    }


def _inspections(rows: list[dict[str, Any]]) -> tuple[HistoryInspection, ...]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("inspection_id")), []).append(row)
    inspections = [
        HistoryInspection(
            inspection_id=inspection_id,
            end_date=own[0].get("inspection_end_date"),
            citations=tuple(
                HistoryCitation(
                    cite_id=str(row.get("citation_id")),
                    reference=row.get("reference") or "",
                    section=row.get("section"),
                    short_description=row.get("short_description") or "",
                )
                for row in own
            ),
        )
        for inspection_id, own in grouped.items()
    ]
    inspections.sort(key=lambda i: (i.end_date or "", i.inspection_id), reverse=True)
    return tuple(inspections)


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    except json.JSONDecodeError as err:
        raise HistoryError(f"{path} is not JSON Lines ({err})") from err


def _meta(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text("utf-8"))
    except json.JSONDecodeError as err:
        raise HistoryError(f"{path} is not JSON ({err})") from err


def _caveat(history: PlantHistory) -> list[str]:
    if not history.caveat:
        return []
    return [f'  FDA: "{history.caveat}" {history.caveat_source}']


def _plural(n: int, word: str) -> str:
    return word if n == 1 else f"{word}s"
