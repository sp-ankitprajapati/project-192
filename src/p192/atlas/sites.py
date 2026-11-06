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
from dataclasses import dataclass
from typing import Any

from p192.atlas.letters import LetterFacts, LetterRef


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
class SiteProfile:
    key: str
    fei_numbers: tuple[str, ...]
    companies: tuple[str, ...]
    country: str | None
    indian_state: str | None
    letters: tuple[SiteLetter, ...]  # newest first
    cfr_section_counts: dict[str, int]  # violation-heading section -> letters, most first
    act_section_counts: dict[str, int]

    @property
    def last_letter_date(self) -> str:
        if not self.letters:
            return ""
        return self.letters[0].letter_issue_date or ""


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
    refs: Iterable[LetterRef], facts: Iterable[LetterFacts]
) -> list[SiteProfile]:
    """Group letters by site; newest letter first within a site, newest site first overall."""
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
    profiles.sort(key=lambda p: p.last_letter_date, reverse=True)
    return profiles


def _counts(per_letter: Iterable[tuple[str, ...]]) -> dict[str, int]:
    return dict(Counter(item for items in per_letter for item in items).most_common())


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))
