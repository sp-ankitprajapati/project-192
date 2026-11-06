"""Per-site profiles: warning letters grouped by the facility they name.

A site is keyed by the first FEI number in its letter (FDA's facility identifier), or by company
name when a letter names no FEI. Every number in a profile traces back to the letters listed in it.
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
    cfr_sections: tuple[str, ...]


@dataclass(frozen=True)
class SiteProfile:
    key: str
    fei_numbers: tuple[str, ...]
    companies: tuple[str, ...]
    country: str | None
    indian_state: str | None
    letters: tuple[SiteLetter, ...]  # newest first
    cfr_section_counts: dict[str, int]  # section -> letters citing it, most cited first

    @property
    def last_letter_date(self) -> str:
        if not self.letters:
            return ""
        return self.letters[0].letter_issue_date or ""


def ref_from_row(row: dict[str, Any]) -> LetterRef:
    return LetterRef(**row)


def facts_from_row(row: dict[str, Any]) -> LetterFacts:
    return LetterFacts(**{k: tuple(v) if isinstance(v, list) else v for k, v in row.items()})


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
        key = f"FEI {fact.fei_numbers[0]}" if fact.fei_numbers else f"company: {company.lower()}"
        groups.setdefault(key, []).append((ref, fact))

    profiles = []
    for key, members in groups.items():
        members.sort(key=lambda m: (m[0].letter_issue_date or "") if m[0] else "", reverse=True)
        letters = tuple(
            SiteLetter(
                url=fact.url,
                letter_issue_date=ref.letter_issue_date if ref else None,
                subject=ref.subject if ref else "",
                cfr_sections=fact.cfr_sections,
            )
            for ref, fact in members
        )
        counts = Counter(section for letter in letters for section in letter.cfr_sections)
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
                cfr_section_counts=dict(counts.most_common()),
            )
        )
    profiles.sort(key=lambda p: p.last_letter_date, reverse=True)
    return profiles


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))
