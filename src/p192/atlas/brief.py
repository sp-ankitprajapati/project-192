"""One-page brief of a plant's public FDA record, to open a first conversation with its QA team.

`python -m p192.atlas brief --fei FEI --atlas DIR` writes one HTML page per plant from the atlas
files red pen reads (`sites.jsonl`, `form483_citations.jsonl` and its metadata, such as `india/`
on the `atlas-data` branch), with the Form 483 baseline and the warning-letter precedents red pen
ships with. Nothing is downloaded. Print the page to PDF from a browser, on A4.

The brief only restates FDA's public data, every figure with its source on the page. It never
grades the plant or predicts what FDA will do, and it quotes FDA: a Form 483 "does not constitute
a final Agency determination" (decision 0008).
"""

from __future__ import annotations

import html
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from p192.atlas.precedents import Precedent
from p192.common.jsonl import read_jsonl
from p192.redpen.form483 import CHECK_OBSERVATIONS, Form483Baseline, load_form483
from p192.redpen.history import (
    CITATIONS_FILE,
    CITATIONS_META,
    SECTION,
    SITES_FILE,
    HistoryError,
    HistoryInspection,
    PlantHistory,
    load_history,
)
from p192.redpen.precedents import PrecedentSet, load_precedents

FORM483_FAQ = (
    "https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/"
    "inspection-references/fda-form-483-frequently-asked-questions"
)
DISCLAIMER = "Prepared by Project 192 from public FDA data. Not affiliated with or endorsed by FDA."
MAX_EXCERPTS = 2  # quotes from other plants' warning letters; more would push past one page
# The checks whose precedents are quoted, in this order, after those the plant's own cites name.
DEFAULT_CHECKS = ("RP001", "RP002", "RP003", "RP006", "RP007")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class BriefError(Exception):
    """No brief can be written for this plant."""


@dataclass(frozen=True)
class AtlasCounts:
    """What the whole atlas holds, for the figures a plant's record is set beside."""

    country: str | None  # FDA's CountryName filter in the citations metadata, when it had one
    program_area: str | None  # the ProgramArea the citations were limited to, e.g. "Drugs"
    inspections: int  # distinct inspections with Form 483 citations
    plants: int
    first_end: str | None  # earliest and latest inspection end dates
    last_end: str | None
    by_section: dict[str, int]  # 21 CFR section -> inspections whose 483 cites it
    letters: int  # distinct warning letters in sites.jsonl
    letters_citing: dict[str, int]  # 21 CFR section -> letters citing it in a violation
    first_letter: str | None
    last_letter: str | None

    def ahead_of(self, section: str) -> list[tuple[str, int]]:
        """The sections cited in more inspections than `section`, most cited first."""
        own = self.by_section.get(section, 0)
        ahead = [(s, n) for s, n in self.by_section.items() if n > own]
        return sorted(ahead, key=lambda item: (-item[1], _section_key(item[0])))


def atlas_counts(atlas_dir: Path) -> AtlasCounts:
    """Count the atlas's inspections and warning letters, all plants together."""
    rows = _rows(atlas_dir / CITATIONS_FILE)
    sites = _rows(atlas_dir / SITES_FILE)
    meta = _meta(atlas_dir / CITATIONS_META)
    inspections: dict[str, set[str]] = {}
    for row in rows:
        if row.get("section"):
            inspections.setdefault(row["section"], set()).add(str(row.get("inspection_id")))
    ends = sorted(row["inspection_end_date"] for row in rows if row.get("inspection_end_date"))
    letters = {
        letter["url"]: letter
        for site in sites
        for letter in site.get("letters") or ()
        if letter.get("url")
    }
    dates = sorted(x["letter_issue_date"] for x in letters.values() if x.get("letter_issue_date"))
    citing: dict[str, int] = {}
    for letter in letters.values():
        for section in set(letter.get("violation_sections") or ()):
            citing[section] = citing.get(section, 0) + 1
    countries = (meta.get("filters") or {}).get("CountryName") or []
    return AtlasCounts(
        country=countries[0] if len(countries) == 1 else None,
        program_area=meta.get("program_area"),
        inspections=len({str(row.get("inspection_id")) for row in rows}),
        plants=len({str(row.get("fei")) for row in rows}),
        first_end=ends[0] if ends else None,
        last_end=ends[-1] if ends else None,
        by_section={section: len(ids) for section, ids in inspections.items()},
        letters=len(letters),
        letters_citing=citing,
        first_letter=dates[0] if dates else None,
        last_letter=dates[-1] if dates else None,
    )


def brief_html(atlas_dir: Path, fei: str, prepared: date, counts: AtlasCounts | None = None) -> str:
    """The brief for one plant, named by its FEI, as a standalone HTML page."""
    try:
        history = load_history(atlas_dir, fei)
    except HistoryError as err:
        raise BriefError(str(err)) from err
    if not history.found:
        raise BriefError(f"{atlas_dir} holds nothing for FEI {history.fei}")
    counts = atlas_counts(atlas_dir) if counts is None else counts
    return render_brief(history, counts, load_form483(), load_precedents(), prepared)


def render_brief(
    history: PlantHistory,
    counts: AtlasCounts,
    baseline: Form483Baseline,
    precedents: PrecedentSet,
    prepared: date,
) -> str:
    """The page. Every value taken from the data is escaped."""
    company = history.companies[0] if history.companies else f"FEI {history.fei}"
    parts = [
        _header(history, company, prepared),
        _figures(history, counts),
        _latest(history.inspections, counts),
        _earlier(history.inspections[1:]),
        _letters(history),
        _context(history, counts, baseline),
        _excerpts(history, precedents),
        _ABOUT,
        _sources(history, counts, baseline, precedents),
    ]
    title = f"{company}, FEI {history.fei}: FDA public record"
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_e(title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n"
        '<main class="page">\n' + "\n".join(part for part in parts if part) + "\n</main>\n"
        "</body>\n</html>\n"
    )


def pick_excerpts(
    history: PlantHistory, precedents: PrecedentSet, limit: int = MAX_EXCERPTS
) -> list[Precedent]:
    """Sentences from other plants' warning letters on what FDA cited here: first the checks
    linked to the plant's own 211.192 cites, newest inspection first, then the others; for each
    check the newest letter; never this plant's own letter, never the same letter twice."""
    order = [
        check
        for cite_id in _plant_cites(history)
        for check, link in CHECK_OBSERVATIONS.items()
        if link.cite_id == cite_id
    ]
    chosen: list[Precedent] = []
    for check in dict.fromkeys([*order, *DEFAULT_CHECKS]):
        if len(chosen) == limit:
            break
        if check not in precedents.scope.topics:
            continue
        used = {p.url for p in chosen}
        candidates = [
            p for p in precedents.for_check(check) if p.url not in used and p.fei != history.fei
        ]
        if candidates:
            chosen.append(max(candidates, key=lambda p: p.letter_date or ""))
    return chosen


def _header(history: PlantHistory, company: str, prepared: date) -> str:
    place = ", ".join(_unique(x for x in (history.city, history.state) if x)) or history.place
    where = f"FEI {history.fei}" + (f" · {place}" if place else "")
    others = history.companies[1:]
    also = (
        f'<div class="also">Also named in FDA records: {_e("; ".join(others))}</div>'
        if others
        else ""
    )
    return (
        "<header>"
        f'<div class="kicker">FDA public record · prepared {_day(prepared.isoformat())}</div>'
        f"<h1>{_e(company)}</h1>"
        f'<div class="sub">{_e(where)}</div>{also}'
        "</header>"
    )


def _figures(history: PlantHistory, counts: AtlasCounts) -> str:
    inspections = history.inspections
    cited = history.inspections_citing_section(SECTION)
    letters = history.letters
    since = f" since {_month(counts.first_letter)}" if counts.first_letter else ""
    tiles = [
        (
            str(len(inspections)),
            f"{_plural(len(inspections), 'inspection')} with a Form 483",
            f"latest ended {_day(inspections[0].end_date)}" if inspections else "",
        ),
        (
            f"{len(cited)} of {len(inspections)}",
            "Form 483s citing investigations",
            f"21 CFR {SECTION}" + (f"; latest {_day(cited[0].end_date)}" if cited else ""),
        ),
        (
            str(len(letters)),
            f"FDA warning {_plural(len(letters), 'letter')}{since}",
            f"latest {_day(letters[0].date)}" if letters else "",
        ),
    ]
    cells = "".join(
        f'<div class="figure"><b>{_e(value)}</b><span>{_e(label)}</span>'
        + (f"<small>{_e(note)}</small>" if note else "")
        + "</div>"
        for value, label, note in tiles
    )
    return f'<section class="figures">{cells}</section>'


def _latest(inspections: tuple[HistoryInspection, ...], counts: AtlasCounts) -> str:
    if not inspections:
        return (
            "<h2>Form 483 citations</h2><p>The atlas holds no Form 483 citations for this plant. "
            "That is not a clean record: FDA's database does not include every inspection.</p>"
        )
    latest = inspections[0]
    where = counts.country or "Atlas"
    citations = sorted(
        latest.citations,
        key=lambda c: (c.section != SECTION, _section_key(c.section or ""), c.cite_id),
    )
    rows = []
    for c in citations:
        mark = ' class="inv"' if c.section == SECTION else ""
        cited = counts.by_section.get(c.section or "", 0)
        rows.append(
            f"<tr{mark}><td>{_e(c.cite_id)}</td><td>{_e(c.reference)}</td>"
            f"<td>{_e(c.short_description)}</td>"
            f'<td class="num">{cited} of {counts.inspections}</td></tr>'
        )
    return (
        f"<h2>Form 483 from the inspection that ended {_day(latest.end_date)}</h2>"
        '<table><colgroup><col class="c-cite"><col class="c-rule"><col><col class="c-num">'
        "</colgroup><thead><tr><th>FDA cite</th><th>Rule</th><th>FDA's short description</th>"
        f'<th class="num">{_e(where)}: inspections citing the section</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _earlier(inspections: tuple[HistoryInspection, ...]) -> str:
    items = []
    for inspection in inspections:
        sections = sorted({c.section for c in inspection.citations if c.section}, key=_section_key)
        named = []
        for section in sections:
            if section == SECTION:
                cites = sorted({c.cite_id for c in inspection.citations if c.section == section})
                named.append(f"<b>{_e(section)} (cite {_e(', '.join(cites))})</b>")
            else:
                named.append(_e(section))
        n = len(inspection.citations)
        items.append(
            f"Inspection ended {_day(inspection.end_date)}: {n} {_plural(n, 'citation')}, "
            f"21 CFR {', '.join(named)}"
        )
    if not items:
        return ""
    return f'<p class="earlier"><b>Earlier Form 483s.</b> {"; ".join(items)}.</p>'


def _letters(history: PlantHistory) -> str:
    if not history.letters:
        return ""
    items = []
    for letter in history.letters:
        cited = (
            f"violations cite 21 CFR {_e(', '.join(letter.violation_sections))}"
            if letter.violation_sections
            else "no 21 CFR section cited in a violation"
        )
        items.append(f'<li><a href="{_attr(letter.url)}">{_day(letter.date)}</a>: {cited}</li>')
    return f'<h2>FDA warning letters to this plant</h2><ul class="letters">{"".join(items)}</ul>'


def _context(history: PlantHistory, counts: AtlasCounts, baseline: Form483Baseline) -> str:
    items = []
    src = baseline.source
    by_cite = {o.cite_id: o for o in baseline.observations}
    for cite_id in _plant_cites(history):
        o = by_cite.get(cite_id)
        if o is None:
            continue
        across = f" across {src['form_483s_issued']} 483s" if src.get("form_483s_issued") else ""
        items.append(
            f"On FDA's drug 483s in FY{src['fiscal_year']}, cite {_e(o.cite_id)} "
            f"“{_e(o.short_description)}” was the {_most(o.rank)} of "
            f"{src['observation_types']} observation types: {o.frequency} times{across}."
        )
    where = f"In {counts.country}, " if counts.country else "In the atlas, "
    kind = "drug inspections" if counts.program_area == "Drugs" else "inspections"
    if counts.inspections:
        items.append(
            f"{_e(where)}{counts.by_section.get(SECTION, 0)} of the {counts.inspections} {kind} "
            f"with a Form 483 in FDA's Data Dashboard ({_span(counts.first_end, counts.last_end)})"
            f" cited 21 CFR {SECTION}, {_standing(counts)}."
        )
    if counts.letters:
        to = f"to plants in {_e(counts.country)}" if counts.country else "in the atlas"
        items.append(
            f"{counts.letters_citing.get(SECTION, 0)} of the {counts.letters} FDA drug CGMP "
            f"warning {_plural(counts.letters, 'letter')} {to}, "
            f"{_span(counts.first_letter, counts.last_letter)}, cite 21 CFR {SECTION} in a "
            "violation."
        )
    lis = "".join(f"<li>{item}</li>" for item in items)
    return f'<h2>Investigations in context</h2><ul class="context">{lis}</ul>'


def _excerpts(history: PlantHistory, precedents: PrecedentSet) -> str:
    blocks = []
    for p in pick_excerpts(history, precedents):
        topic = precedents.scope.topics.get(p.check_id, "")
        blocks.append(
            '<div class="quote">'
            f'<div class="topic">{_e(topic[:1].upper() + topic[1:])}</div>'
            f"<blockquote>“{_e(p.excerpt)}”</blockquote>"
            f'<div class="cite">FDA warning letter to <a href="{_attr(p.url)}">{_e(p.company)}</a>'
            f", {_day(p.letter_date)}, violation {p.violation}</div></div>"
        )
    if not blocks:
        return ""
    return "<h2>What FDA wrote about investigations at other plants</h2>" + "".join(blocks)


_ABOUT = (
    '<p class="about"><b>About red pen.</b> Project 192\'s red pen reads a de-identified '
    "deviation or OOS investigation and flags what an FDA investigator would question, each flag "
    "with its rule and FDA's warning-letter precedents. It is a checklist for a qualified "
    "reviewer, and it never approves or closes an investigation.</p>"
)


def _sources(
    history: PlantHistory,
    counts: AtlasCounts,
    baseline: Form483Baseline,
    precedents: PrecedentSet,
) -> str:
    src = baseline.source
    # the metadata's scope names its own subject ("Form 483 citations from FDA's Data Dashboard")
    scope = history.citations_scope or "Form 483 citations: scope unknown, no citations metadata"
    caveat = (
        f" FDA: “{_e(history.caveat)}” {_link(history.caveat_source)}" if history.caveat else ""
    )
    issued = f"{src['form_483s_issued']} drug 483s, " if src.get("form_483s_issued") else ""
    letters = (
        f"FDA drug CGMP warning letters to plants in {_e(counts.country)}"
        if counts.country
        else "FDA drug CGMP warning letters in the atlas"
    )
    items = [
        f"{_e(scope)}.{caveat}",
        f"FDA-wide counts: {_e(src['title'])}, {_e(src['tab'])} tab ({issued}inspections ending "
        f"{_e(src['inspections_window'])}). FDA says the files miss 483s prepared by hand. "
        f"{_link(src['file'])}",
        f"Warning letters: {letters}, {_span(counts.first_letter, counts.last_letter)}. Quotes "
        f"are verbatim from the letters linked ({_e(precedents.scope.scope)}).",
        "A Form 483 lists an investigator's observations at the end of an inspection; FDA says it "
        f"“does not constitute a final Agency determination”. {_link(FORM483_FAQ)}",
    ]
    lis = "".join(f"<li>{item}</li>" for item in items)
    return (
        f'<footer><h3>Sources <span class="disclaimer">{DISCLAIMER}</span></h3>'
        f"<ol>{lis}</ol></footer>"
    )


def _standing(counts: AtlasCounts) -> str:
    own = counts.by_section.get(SECTION, 0)
    ahead = counts.ahead_of(SECTION)
    level = sorted(s for s, n in counts.by_section.items() if n == own and s != SECTION)
    if not ahead:
        if level:
            return f"as often as 21 CFR {', '.join(level)}, more than any other section"
        return "more than any other section"
    if len(ahead) == 1:
        section, n = ahead[0]
        return f"second only to 21 CFR {section} ({n})"
    return f"{_ordinal(len(ahead) + 1)} of the {len(counts.by_section)} sections cited"


def _plant_cites(history: PlantHistory) -> list[str]:
    """The plant's 211.192 cite IDs, newest inspection first, each once."""
    cites = (
        c.cite_id
        for inspection in history.inspections
        for c in inspection.citations
        if c.section == SECTION
    )
    return list(dict.fromkeys(cites))


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        return list(read_jsonl(path))
    except json.JSONDecodeError as err:
        raise BriefError(f"{path} is not JSON Lines ({err})") from err


def _meta(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text("utf-8"))
    except json.JSONDecodeError as err:
        raise BriefError(f"{path} is not JSON ({err})") from err


def _section_key(section: str) -> tuple[int, ...]:
    """'211.84' -> (211, 84), so 211.84 sorts before 211.192."""
    return tuple(
        int("".join(ch for ch in part if ch.isdigit()) or 0) for part in section.split(".")
    )


def _day(iso: str | None) -> str:
    """'2026-07-28' -> '28 Jul 2026'."""
    if not iso:
        return "date not given"
    try:
        return f"{int(iso[8:10])} {_MONTHS[int(iso[5:7]) - 1]} {iso[:4]}"
    except (ValueError, IndexError):
        return _e(iso)


def _month(iso: str | None) -> str:
    """'2021-09-17' -> 'Sep 2021'."""
    try:
        return f"{_MONTHS[int((iso or '')[5:7]) - 1]} {(iso or '')[:4]}"
    except (ValueError, IndexError):
        return "date not given"


def _span(first: str | None, last: str | None) -> str:
    if not first or not last:
        return ""
    return _month(first) if _month(first) == _month(last) else f"{_month(first)} to {_month(last)}"


def _most(rank: int) -> str:
    return "most frequent" if rank == 1 else f"{_ordinal(rank)} most frequent"


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _plural(n: int, word: str) -> str:
    return word if n == 1 else f"{word}s"


def _unique(values: Iterable[str]) -> list[str]:
    """The values in order, without repeats that differ only in case."""
    seen: set[str] = set()
    kept = []
    for value in values:
        if value.casefold() not in seen:
            seen.add(value.casefold())
            kept.append(value)
    return kept


def _link(url: str | None) -> str:
    return f'<a href="{_attr(url)}">{_e(url)}</a>' if url else ""


def _e(text: object) -> str:
    """Escape text for an element's content."""
    return html.escape(str(text), quote=False)


def _attr(text: object) -> str:
    """Escape text for an attribute value."""
    return html.escape(str(text), quote=True)


STYLE = """
@page { size: A4; margin: 12mm 14mm 11mm; }
:root {
  --ink: #1b2129; --muted: #5a6472; --rule: #dde2e8; --accent: #1f5a78; --tint: #edf4f8;
}
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body {
  margin: 0; background: #fff; color: var(--ink);
  font: 9pt/1.4 Inter, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
.page { max-width: 182mm; margin: 0 auto; padding: 6mm 0; }
@media print { .page { padding: 0; } }
a { color: var(--accent); text-decoration: none; }
header { border-bottom: 1px solid var(--rule); padding-bottom: 3mm; }
.kicker {
  font-size: 7.4pt; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase;
  color: var(--accent);
}
h1 {
  font: 600 19pt/1.15 Lora, Georgia, "Times New Roman", serif; margin: 1.6mm 0 0.8mm;
}
.sub { color: var(--muted); font-size: 9.5pt; }
.also { color: var(--muted); font-size: 8pt; margin-top: 0.6mm; }
.figures { display: grid; grid-template-columns: repeat(3, 1fr); gap: 4mm; margin: 3.4mm 0 0; }
.figure { border-top: 2px solid var(--accent); padding-top: 1.4mm; }
.figure b { display: block; font-size: 16pt; font-weight: 600; line-height: 1.1; }
.figure span { display: block; font-size: 8.2pt; }
.figure small { display: block; color: var(--muted); font-size: 7.6pt; }
h2 {
  font-size: 9.8pt; font-weight: 600; color: var(--accent); margin: 3.6mm 0 1.2mm;
  padding-bottom: 0.7mm; border-bottom: 1px solid var(--rule);
}
h3 { font-size: 8.6pt; font-weight: 600; margin: 2.2mm 0 0.8mm; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 8.2pt; }
col.c-cite { width: 9%; }
col.c-rule { width: 22%; }
col.c-num { width: 18%; }
th {
  text-align: left; font-size: 7pt; font-weight: 600; letter-spacing: 0.03em;
  text-transform: uppercase; color: var(--muted); padding: 0.6mm 1.6mm;
  border-bottom: 1px solid var(--rule); vertical-align: bottom;
}
td { padding: 0.5mm 1.6mm; border-bottom: 1px solid var(--rule); vertical-align: top; }
tr.inv td { background: var(--tint); font-weight: 600; }
tr.inv td:first-child { box-shadow: inset 2px 0 0 var(--accent); }
.num { text-align: right; font-variant-numeric: tabular-nums; }
td.num { white-space: nowrap; }
ul, ol { margin: 0; padding-left: 4.5mm; }
li { margin: 0.5mm 0; }
.about { margin: 2.6mm 0 0; font-size: 8pt; color: var(--muted); }
.about b { color: var(--ink); }
.quote { margin: 0 0 1.6mm; }
.topic { font-size: 7.6pt; font-weight: 600; color: var(--muted); }
blockquote {
  margin: 0.6mm 0 0.4mm; padding: 0.4mm 0 0.4mm 3mm; border-left: 2px solid var(--rule);
  font: italic 9pt/1.42 Lora, Georgia, "Times New Roman", serif;
}
.cite { font-size: 7.8pt; color: var(--muted); padding-left: 3mm; }
footer {
  margin-top: 4mm; padding-top: 1.6mm; border-top: 1px solid var(--rule);
  font-size: 6.9pt; line-height: 1.35; color: var(--muted);
}
footer h3 { font-size: 7.2pt; margin: 0 0 0.6mm; color: var(--muted); }
footer a { word-break: break-all; }
.disclaimer { margin-left: 2mm; font-weight: 600; color: var(--ink); }
.earlier { margin: 1.6mm 0 0; font-size: 8.2pt; }
"""
