"""FDA warning letters: listing rows, letter pages, and the facts we extract from them.

Checked against FDA's live pages on 2026-11-06: the listing page, its JSON endpoint and 57
letters (tests/fixtures/fda/ holds samples; CLAUDE.md "Domain notes" records what we learned).
FDA changes its site from time to time; when a run finds no rows or no FEI numbers, save fresh
pages with `probe` or `download` and re-check these patterns against them.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from p192.atlas.cfr import (
    find_cfr_citations,
    find_ich_references,
    find_violation_citations,
    unique_in_order,
)
from p192.common.html import Cell, html_to_text, parse_cell_html, parse_tables

FDA_BASE = "https://www.fda.gov"
LISTING_URL = (
    FDA_BASE + "/inspections-compliance-enforcement-and-criminal-investigations"
    "/compliance-actions-and-activities/warning-letters"
)

# Listing columns we need, found by case-insensitive substring match on the header text.
LISTING_HEADERS: dict[str, tuple[str, ...]] = {
    "posted_date": ("posted",),
    "letter_issue_date": ("letter issue", "issue date"),
    "company": ("company",),
    "issuing_office": ("issuing office", "office"),
    "subject": ("subject",),
}

COUNTRIES = (
    "India", "China", "United States", "USA", "Canada", "Mexico", "Brazil", "Germany", "Italy",
    "France", "Spain", "Ireland", "United Kingdom", "Switzerland", "Netherlands", "Belgium",
    "Denmark", "Sweden", "Israel", "Japan", "Republic of Korea", "South Korea", "Taiwan",
    "Singapore", "Bangladesh", "Pakistan", "Vietnam", "Thailand", "Malaysia", "Australia",
)  # fmt: skip
INDIAN_STATES = (
    "Andhra Pradesh", "Assam", "Bihar", "Chandigarh", "Chhattisgarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra",
    "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Uttar Pradesh", "Uttarakhand", "West Bengal",
)  # fmt: skip
# Other spellings seen in letters ("Gujrat" in a 2023 letter), older names, and the two union
# territories merged in January 2020.
STATE_ALIASES = {
    "Gujrat": "Gujarat", "Orissa": "Odisha", "Pondicherry": "Puducherry",
    "Uttaranchal": "Uttarakhand", "Telengana": "Telangana",
    "Dadra and Nagar Haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "Daman and Diu": "Dadra and Nagar Haveli and Daman and Diu",
}  # fmt: skip
# Cities of Indian drug-making hubs, for addresses that name no state. Only cities whose state
# is unambiguous; matched as whole words.
CITY_STATES = {
    "Mumbai": "Maharashtra", "Thane": "Maharashtra", "Pune": "Maharashtra",
    "Aurangabad": "Maharashtra", "Hyderabad": "Telangana", "Bengaluru": "Karnataka",
    "Bangalore": "Karnataka", "Ahmedabad": "Gujarat", "Vadodara": "Gujarat", "Baroda": "Gujarat",
    "Ankleshwar": "Gujarat", "Vapi": "Gujarat", "Chennai": "Tamil Nadu",
    "Visakhapatnam": "Andhra Pradesh", "Baddi": "Himachal Pradesh", "Pithampur": "Madhya Pradesh",
    "Indore": "Madhya Pradesh", "Haridwar": "Uttarakhand", "Sanand": "Gujarat",
    "Bhiwadi": "Rajasthan", "Hosur": "Tamil Nadu",
    "Silvassa": "Dadra and Nagar Haveli and Daman and Diu",
}  # fmt: skip

# The listing's full-text search field (verified on the live page, 2026-11-06).
FULLTEXT_PARAM = "search_api_fulltext"
_DRUPAL_SETTINGS_RE = re.compile(
    r'<script[^>]*data-drupal-selector="drupal-settings-json"[^>]*>(.*?)</script>', re.DOTALL
)
_MARCS_RE = re.compile(r"MARCS-CMS\s*(?:#|No\.?|Number)?\s*:?\s*(\d{5,7})", re.IGNORECASE)
# "FEI 3035364398" and "FDA Establishment Identifier (FEI) 3035364398" both occur
_FEI_RE = re.compile(r"\bFEI\)?\s*(?:#|No\.?|Number)?\s*:?\s*(\d{7,10})\b")
_US_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
# The address block sits before the salutation; this caps how far we look when there is none.
_HEADER_FALLBACK_CHARS = 2000
_RECIPIENT_RE = re.compile(r"\bRecipient:(.*?)\bIssuing Office", re.DOTALL)
# The facility a letter is about: "inspected your drug manufacturing facility, <name>, FEI <n>,
# at <address>, from <dates>", or "...for your facility, <name>, FEI <n>, at <address>. This..."
# Some letters drop the "FEI" label and give the bare number after a comma.
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_FACILITY_RE = re.compile(r"\byour (?:[\w-]+ ){0,3}(?:facility|laboratory)\b")
_SITE_NUMBER_RE = re.compile(r"(?:,\s*|\bFEI\)?\s*(?:#|No\.?|Number)?\s*:?\s*)(\d{7,10})\b")
_SITE_NUMBER_REACH = 200  # how far after "your ... facility" the FEI may appear
_ADDRESS_END_RE = re.compile(rf",?\s+from\s+(?:{_MONTHS})\b|\.\s+This\b|\n\s*\n")
_ADDRESS_LEAD_RE = re.compile(r"^[\s,]*(?:located\s+)?(?:at\s+)?")
_ADDRESS_MAX_CHARS = 300
# FD&C Act sections in chapters V (drugs), VII (inspections, records) and VIII (imports),
# e.g. "section 501(a)(2)(B)", "sections 501(a)(2)(B) and 502(a)", "section 505G(a)(1)".
_ACT_SECTION = r"[578]\d{2}(?:[A-Z](?:\([a-zA-Z0-9]{1,4}\))*|(?:\([a-zA-Z0-9]{1,4}\))+)"
_ACT_LIST_RE = re.compile(
    rf"\bsections?\s+({_ACT_SECTION}(?:(?:,|,?\s+and|,?\s+or)\s+{_ACT_SECTION})*)"
)
_ACT_ONE_RE = re.compile(_ACT_SECTION)


@dataclass(frozen=True)
class LetterRef:
    """One row of FDA's warning-letter listing."""

    url: str
    company: str
    letter_issue_date: str | None  # ISO yyyy-mm-dd
    posted_date: str | None
    issuing_office: str
    subject: str

    @property
    def is_drug_cgmp(self) -> bool:
        office = self.issuing_office.lower()
        return "cgmp" in self.subject.lower() and ("drug evaluation" in office or "cder" in office)


@dataclass(frozen=True)
class LetterFacts:
    """What we extract from one letter's text. Every field traces back to that text."""

    url: str
    marcs_cms: str | None
    fei_numbers: tuple[str, ...]
    country: str | None  # where the facility is; see place_source
    indian_state: str | None
    cfr_sections: tuple[str, ...]  # every section mentioned, unique, reading order
    cfr_citations: tuple[str, ...]  # unique with paragraphs, e.g. ("211.22(d)",)
    ich_references: tuple[str, ...]
    text_chars: int
    site_fei: str | None = None  # the FEI in the sentence naming the facility
    site_address: str | None = None  # that sentence's address, verbatim
    place_source: str | None = None  # "site address", "recipient address" or "letter header"
    act_sections: tuple[str, ...] = ()  # FD&C Act sections, e.g. ("501(a)(2)(B)",)
    # sections cited in parentheses after a violation, as FDA does: "... (21 CFR 211.192)."
    violation_sections: tuple[str, ...] = ()


def column_map(headers: list[str]) -> dict[str, int]:
    """Map our field names to column positions; fields with no matching header are left out."""
    lowered = [h.lower() for h in headers]
    mapping: dict[str, int] = {}
    for name, needles in LISTING_HEADERS.items():
        for i, header in enumerate(lowered):
            if i not in mapping.values() and any(n in header for n in needles):
                mapping[name] = i
                break
    return mapping


def _iso_date(cell: Cell) -> str | None:
    for value in cell.datetimes:
        if re.match(r"\d{4}-\d{2}-\d{2}", value):
            return value[:10]
    match = _US_DATE_RE.search(cell.text)
    if match:
        month, day, year = (int(g) for g in match.groups())
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            return None
    return None


def refs_from_rows(headers: list[str], rows: list[list[Cell]], base_url: str) -> list[LetterRef]:
    columns = column_map(headers)
    if "company" not in columns:
        return []

    def cell(row: list[Cell], name: str) -> Cell:
        index = columns.get(name)
        return row[index] if index is not None and index < len(row) else Cell()

    refs = []
    for row in rows:
        company = cell(row, "company")
        if not company.links:
            continue
        refs.append(
            LetterRef(
                url=urllib.parse.urljoin(base_url, company.links[0]),
                company=company.text,
                letter_issue_date=_iso_date(cell(row, "letter_issue_date")),
                posted_date=_iso_date(cell(row, "posted_date")),
                issuing_office=cell(row, "issuing_office").text,
                subject=cell(row, "subject").text,
            )
        )
    return refs


def parse_listing_html(html: str, base_url: str = FDA_BASE) -> tuple[list[str], list[LetterRef]]:
    """Headers and letter rows from the first table that looks like the listing."""
    for table in parse_tables(html):
        refs = refs_from_rows(table.headers, table.rows, base_url)
        if refs:
            return table.headers, refs
    tables = parse_tables(html)
    return (tables[0].headers if tables else []), []


def parse_datatables_json(
    payload: dict[str, Any], headers: list[str], base_url: str = FDA_BASE
) -> list[LetterRef]:
    """Rows from a DataTables-style JSON response: {"data": [[cell_html, ...], ...]}."""
    rows = []
    for raw in payload.get("data", []):
        values = list(raw.values()) if isinstance(raw, dict) else list(raw)
        rows.append([parse_cell_html(str(v)) for v in values])
    return refs_from_rows(headers, rows, base_url)


@dataclass(frozen=True)
class DataTablesSource:
    """How the listing page loads its rows: a server-side DataTables endpoint returning JSON."""

    ajax_url: str
    base_params: tuple[tuple[str, str], ...]  # the page's own fixed request parameters
    sortable: tuple[bool, ...]  # one flag per column
    total: int | None  # row count the page announces


def datatables_source(html: str, base_url: str = FDA_BASE) -> DataTablesSource | None:
    """Read the endpoint from the page's Drupal settings, as the page's own script does."""
    match = _DRUPAL_SETTINGS_RE.search(html)
    if not match:
        return None
    try:
        settings = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    for conf in (settings.get("datatables") or {}).values():
        ajax = conf.get("ajax") or {}
        if not conf.get("serverSide") or not ajax.get("url"):
            continue
        params = tuple((str(k), str(v)) for k, v in (ajax.get("data") or {}).items())
        sortable = tuple(bool(col.get("bSortable", True)) for col in conf.get("aoColumns") or [])
        total = conf.get("deferLoading")
        return DataTablesSource(
            ajax_url=urllib.parse.urljoin(base_url, ajax["url"]),
            base_params=params,
            sortable=sortable,
            total=total if isinstance(total, int) else None,
        )
    return None


def datatables_page_url(
    source: DataTablesSource, start: int, length: int, search: str | None = None
) -> str:
    """One page of rows, most recently posted first, requested the way the page itself does.

    `search` uses the listing's full-text box, which also matches word prefixes ("India" finds
    "Indiana"), so it narrows the list but does not decide a letter's country.
    """
    params: list[tuple[str, str]] = [("draw", "1")]
    for i, sortable in enumerate(source.sortable):
        params += [
            (f"columns[{i}][data]", str(i)),
            (f"columns[{i}][name]", ""),
            (f"columns[{i}][searchable]", "true"),
            (f"columns[{i}][orderable]", "true" if sortable else "false"),
            (f"columns[{i}][search][value]", ""),
            (f"columns[{i}][search][regex]", "false"),
        ]
    params += [
        ("order[0][column]", "0"),
        ("order[0][dir]", "desc"),
        ("start", str(start)),
        ("length", str(length)),
        ("search[value]", ""),
        ("search[regex]", "false"),
        *source.base_params,
    ]
    if search:
        params.append((FULLTEXT_PARAM, search))
    return source.ajax_url + "?" + urllib.parse.urlencode(params)


def listing_hints(html: str, max_per_term: int = 3) -> list[str]:
    """Short snippets around words that reveal how the listing loads or exports its data."""
    hints = []
    for term in ("datatables", "views/ajax", "view_name", "export", ".csv", ".xlsx", ".json"):
        for match in list(re.finditer(re.escape(term), html, re.IGNORECASE))[:max_per_term]:
            snippet = html[max(match.start() - 80, 0) : match.end() + 80]
            hints.append(f"[{term}] " + " ".join(snippet.split()))
    return hints


def _header_block(text: str) -> str:
    salutation = text.find("Dear ")
    return text[:salutation] if salutation > 0 else text[:_HEADER_FALLBACK_CHARS]


def _recipient_block(text: str) -> str | None:
    """The "Recipient:" block of recent letters: name, title, company, then the postal address."""
    match = _RECIPIENT_RE.search(text[: _HEADER_FALLBACK_CHARS * 2])
    return match.group(1) if match else None


def _first_name_in(text: str, names: tuple[str, ...]) -> str | None:
    best: tuple[int, str] | None = None
    for name in names:
        match = re.search(rf"\b{re.escape(name)}\b", text)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), name)
    return best[1] if best else None


def _last_name_in(text: str, names: tuple[str, ...]) -> str | None:
    """The name ending last in `text`; the longer name wins a tie ("... and Daman and Diu")."""
    best: tuple[int, int, str] | None = None
    for name in names:
        for match in re.finditer(rf"\b{re.escape(name)}\b", text):
            candidate = (match.end(), len(name), name)
            if best is None or candidate > best:
                best = candidate
    return best[2] if best else None


def _site(text: str) -> tuple[str | None, str | None]:
    """FEI and verbatim address of the facility the letter is about, from its opening sentence."""
    for match in _FACILITY_RE.finditer(text):
        number = _SITE_NUMBER_RE.search(text, match.end(), match.end() + _SITE_NUMBER_REACH)
        if number is None:
            continue
        tail = text[number.end() : number.end() + _ADDRESS_MAX_CHARS]
        end = _ADDRESS_END_RE.search(tail)
        address = _ADDRESS_LEAD_RE.sub("", tail[: end.start()] if end else tail)
        address = " ".join(address.split()).strip(" ,.")  # line breaks inside the sentence
        return number.group(1), address or None
    return None, None


def indian_state_in(address: str) -> str | None:
    """The Indian state an address names: by name, older spelling, or a hub city in CITY_STATES."""
    names = INDIAN_STATES + tuple(STATE_ALIASES)
    state = _last_name_in(address, names)
    if state is None:
        city = _last_name_in(address, tuple(CITY_STATES))
        return CITY_STATES[city] if city else None
    return STATE_ALIASES.get(state, state)


def _place_in(address: str) -> tuple[str | None, str | None]:
    """Country and Indian state named in an address that ends with them, as addresses do."""
    country = _last_name_in(address, COUNTRIES)
    state = indian_state_in(address) if country in (None, "India") else None
    if country is None and state is not None:
        country = "India"
    if country == "USA":
        country = "United States"
    return country, state


def _place(text: str, site_address: str | None) -> tuple[str | None, str | None, str | None]:
    """Where the facility is: (country, Indian state, which text said so).

    The facility's own address comes first: letters to a US head office often concern a plant in
    India. Then the "Recipient:" block (its last names win, so "Granules India Limited" in
    Telangana stays in Telangana). Older letters have neither; there the first names before
    the salutation are used.
    """
    if site_address:
        country, state = _place_in(site_address)
        if country:
            return country, state, "site address"
    block = _recipient_block(text)
    if block is not None:
        country, state = _place_in(block)
        if country:
            return country, state, "recipient address"
    header = _header_block(text)
    country = _first_name_in(header, COUNTRIES)
    if country == "USA":
        country = "United States"
    state = _first_name_in(header, INDIAN_STATES) if country == "India" else None
    return country, state, "letter header" if country else None


def find_act_sections(text: str) -> list[str]:
    """FD&C Act sections cited as "section 501(a)(2)(B)", in reading order, repeats included."""
    return [one for match in _ACT_LIST_RE.finditer(text) for one in _ACT_ONE_RE.findall(match[1])]


def parse_letter_text(url: str, text: str) -> LetterFacts:
    site_fei, site_address = _site(text)
    country, state, place_source = _place(text, site_address)
    citations = find_cfr_citations(text)
    marcs = _MARCS_RE.search(text)
    return LetterFacts(
        url=url,
        marcs_cms=marcs.group(1) if marcs else None,
        fei_numbers=tuple(unique_in_order(m.group(1) for m in _FEI_RE.finditer(text))),
        country=country,
        indian_state=state,
        cfr_sections=tuple(unique_in_order(c.section_key for c in citations)),
        cfr_citations=tuple(unique_in_order(c.key for c in citations)),
        ich_references=tuple(unique_in_order(r.code for r in find_ich_references(text))),
        text_chars=len(text),
        site_fei=site_fei,
        site_address=site_address,
        place_source=place_source,
        act_sections=tuple(unique_in_order(find_act_sections(text))),
        violation_sections=tuple(
            unique_in_order(c.section_key for c in find_violation_citations(text))
        ),
    )


def parse_letter_html(url: str, html: str) -> LetterFacts:
    return parse_letter_text(url, html_to_text(html))
