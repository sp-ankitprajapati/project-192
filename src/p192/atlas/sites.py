"""Per-site profiles: warning letters grouped by the facility they are about.

A site is keyed by the FEI number in the sentence naming the facility (FDA's facility
identifier), else the first FEI in the letter, else the company name. Every count in a profile
traces back to the letters listed in it, and each letter keeps the address text its location
came from.
"""

from __future__ import annotations

import urllib.parse
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from p192.atlas.dashboard import Citation
from p192.atlas.letters import LetterFacts, LetterRef, indian_state_in


@dataclass(frozen=True)
class SiteLetter:
    url: str
    letter_issue_date: str | None
    subject: str
    violation_sections: tuple[str, ...]  # 21 CFR sections in its violation headings
    act_sections: tuple[str, ...]
    site_address: str | None
    place_source: str | None


@dataclass(frozen=True)
class Form483Inspection:
    """One inspection with a Form 483, from FDA's Data Dashboard."""

    inspection_id: str
    end_date: str | None
    references: tuple[str, ...]  # what FDA cited, as given, e.g. "21 CFR 211.192"
    program_areas: tuple[str, ...]


@dataclass(frozen=True)
class SiteProfile:
    key: str
    fei_numbers: tuple[str, ...]
    companies: tuple[str, ...]
    country: str | None
    indian_state: str | None
    letters: tuple[SiteLetter, ...]  # newest first
    cfr_section_counts: dict[str, int]  # violation-heading section -> letters, most first
    act_section_counts: dict[str, int]
    form483_inspections: tuple[Form483Inspection, ...] = ()  # newest first
    city: str | None = None  # from FDA's citations, for plants known only from them
    # 21 CFR section -> inspections whose 483 cites it, most first
    form483_section_counts: dict[str, int] = field(default_factory=dict)

    @property
    def last_letter_date(self) -> str:
        if not self.letters:
            return ""
        return self.letters[0].letter_issue_date or ""

    @property
    def last_inspection_date(self) -> str:
        if not self.form483_inspections:
            return ""
        return self.form483_inspections[0].end_date or ""

    @property
    def last_activity(self) -> str:
        """The newer of the last warning letter and the last inspection with a 483."""
        return max(self.last_letter_date, self.last_inspection_date)


def ref_from_row(row: dict[str, Any]) -> LetterRef:
    return LetterRef(**row)


def facts_from_row(row: dict[str, Any]) -> LetterFacts:
    return LetterFacts(**{k: tuple(v) if isinstance(v, list) else v for k, v in row.items()})


def site_key(fact: LetterFacts, company: str) -> str:
    fei = fact.site_fei or (fact.fei_numbers[0] if fact.fei_numbers else None)
    return f"FEI {fei}" if fei else f"company: {company.lower()}"


def _company_from_url(url: str) -> str:
    return urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]


def build_site_profiles(
    refs: Iterable[LetterRef],
    facts: Iterable[LetterFacts],
    citations: Iterable[Citation] = (),
) -> list[SiteProfile]:
    """Group letters, and Form 483 citations when given, by site (FEI).

    Newest letter and inspection first within a site, most recent activity first overall. A plant
    with 483 citations but no warning letter gets a profile of its own.
    """
    ref_by_url = {ref.url: ref for ref in refs}
    groups: dict[str, list[tuple[LetterRef | None, LetterFacts]]] = {}
    for fact in facts:
        ref = ref_by_url.get(fact.url)
        company = ref.company if ref else _company_from_url(fact.url)
        groups.setdefault(site_key(fact, company), []).append((ref, fact))

    profiles = []
    for key, members in groups.items():
        members.sort(key=lambda m: (m[0].letter_issue_date or "") if m[0] else "", reverse=True)
        letters = tuple(
            SiteLetter(
                url=fact.url,
                letter_issue_date=ref.letter_issue_date if ref else None,
                subject=ref.subject if ref else "",
                violation_sections=fact.violation_sections,
                act_sections=fact.act_sections,
                site_address=fact.site_address,
                place_source=fact.place_source,
            )
            for ref, fact in members
        )
        newest = members[0][1]
        profiles.append(
            SiteProfile(
                key=key,
                fei_numbers=_unique(fei for _, fact in members for fei in fact.fei_numbers),
                companies=_unique(
                    ref.company if ref else _company_from_url(fact.url) for ref, fact in members
                ),
                country=newest.country,
                indian_state=newest.indian_state,
                letters=letters,
                cfr_section_counts=_counts(letter.violation_sections for letter in letters),
                act_section_counts=_counts(letter.act_sections for letter in letters),
            )
        )
    profiles = _with_form483(profiles, citations)
    profiles.sort(key=lambda p: p.last_activity, reverse=True)
    return profiles


def _with_form483(profiles: list[SiteProfile], citations: Iterable[Citation]) -> list[SiteProfile]:
    by_fei: dict[str, list[Citation]] = {}
    for citation in citations:
        by_fei.setdefault(citation.fei, []).append(citation)
    if not by_fei:
        return profiles
    result, matched = [], set()
    for profile in profiles:
        # Join on the plant's own FEI only: a letter can name other plants' FEIs (Eugia's 2026
        # letter names two other Eugia units), and their inspections are not this plant's.
        fei = profile.key.removeprefix("FEI ") if profile.key.startswith("FEI ") else None
        own = by_fei.get(fei, []) if fei else []
        if own:
            matched.add(fei)
        inspections, counts = _inspections(own)
        result.append(
            replace(profile, form483_inspections=inspections, form483_section_counts=counts)
        )
    for fei, own in by_fei.items():
        if fei in matched:
            continue
        inspections, counts = _inspections(own)
        newest = max(own, key=lambda c: c.inspection_end_date or "")
        result.append(
            SiteProfile(
                key=f"FEI {fei}",
                fei_numbers=(fei,),
                companies=_unique(
                    c.firm
                    for c in sorted(own, key=lambda c: c.inspection_end_date or "", reverse=True)
                    if c.firm
                ),
                country=newest.country,
                indian_state=_state(newest) if newest.country == "India" else None,
                city=newest.city,
                letters=(),
                cfr_section_counts={},
                act_section_counts={},
                form483_inspections=inspections,
                form483_section_counts=counts,
            )
        )
    return result


def _inspections(citations: list[Citation]) -> tuple[tuple[Form483Inspection, ...], dict[str, int]]:
    grouped: dict[str, list[Citation]] = {}
    for citation in citations:
        grouped.setdefault(citation.inspection_id, []).append(citation)
    inspections = sorted(
        (
            Form483Inspection(
                inspection_id=inspection_id,
                end_date=own[0].inspection_end_date,
                references=_unique(c.reference for c in own if c.reference),
                program_areas=_unique(c.program_area for c in own if c.program_area),
            )
            for inspection_id, own in grouped.items()
        ),
        key=lambda i: (i.end_date or "", i.inspection_id),
        reverse=True,
    )
    sections = Counter(
        section for own in grouped.values() for section in {c.section for c in own if c.section}
    )
    return tuple(inspections), dict(sections.most_common())


def _state(citation: Citation) -> str | None:
    """FDA leaves State empty for Indian plants (checked on run 42208549288), so the state comes
    from FDA's State when given, else from the city when it is a hub city we know; never guessed."""
    return indian_state_in(" ".join(x for x in (citation.state, citation.city) if x))


def _counts(per_letter: Iterable[tuple[str, ...]]) -> dict[str, int]:
    return dict(Counter(item for items in per_letter for item in items).most_common())


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))
