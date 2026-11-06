"""Warning-letter precedents for red pen checks: where FDA's own findings make a check's point.

`python -m p192.atlas precedents` reads saved letter pages, never fda.gov. For each letter in
scope it keeps the numbered violations headed by one 21 CFR section (21 CFR 211.192 for the red
pen), then runs each topic's fixed pattern over FDA's findings, sentence by sentence. The
findings are the violation's text after its heading and before "In response to this letter",
where FDA turns to what the firm must send back. Each match keeps one sentence, verbatim.

The patterns were checked by hand against every match in atlas run 42180018472 (decision 0003).
They also reject sentences such as "Well-documented, thorough, and scientifically sound
investigations are necessary to identify the root cause", which name a topic without finding
fault. Change a pattern only with the same review of every match.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from p192.atlas.letters import LetterFacts, LetterRef, parse_letter_text
from p192.atlas.violations import Violation, find_violations

# Where FDA's findings end and its requests begin, in every 211.192 violation of the India run.
_REQUESTS_START = "In response to this letter"
# Words by which FDA finds fault. "failures" is left out on purpose: it names the event, not
# a fault ("dissolution failures for ... extended-release capsules").
_FAULT = (
    r"(?:not|no|never|neither|nor|without|lack(?:ed|s|ing)?|fail(?:ed|s|ing)?"
    r"|insufficient(?:ly)?|inadequate(?:ly)?|unsupported)"
)
_OOS_CONTEXT = re.compile(
    r"\bOOS\b|\bout[- ]of[- ]specification\b|\bOOT\b|\bout[- ]of[- ]trend\b", re.IGNORECASE
)
# A sentence ends at . ! or ? (optionally closed by a quote or bracket) before whitespace,
# except after these abbreviations.
_SENTENCE_END_RE = re.compile(r"[.!?][\"”’)]*\s+")
_ABBREVIATIONS = (
    "U.S.", "No.", "Nos.", "e.g.", "i.e.", "etc.", "vs.", "approx.", "Inc.", "Ltd.", "Pvt.",
    "Co.", "Dr.", "Mr.", "Ms.", "Mrs.",
)  # fmt: skip


@dataclass(frozen=True)
class Topic:
    check_id: str  # the red pen check this topic backs, e.g. "RP001"
    label: str
    pattern: re.Pattern[str]  # a sentence of FDA's findings that makes the point
    context: re.Pattern[str] | None = None  # must also occur somewhere in the findings


TOPICS: tuple[Topic, ...] = (
    Topic(
        check_id="RP001",
        label="root cause not supported by evidence, or put down to human or analyst error",
        pattern=re.compile(
            r"\b(?:human|analyst|operator|personnel|sample preparation)\s+errors?\b"
            rf"|\b{_FAULT}\b[^.;]{{0,100}}\broot[- ]causes?\b",
            re.IGNORECASE,
        ),
    ),
    Topic(
        check_id="RP002",
        label="investigation not extended to other batches or products",
        pattern=re.compile(
            rf"\b{_FAULT}\b[^.;]{{0,100}}"
            r"\b(?:(?:extend|expand)(?:ed|ing|s)?\s+(?:to|into|the|your|its|their)\b"
            r"|other\s+(?:\w+\s+){0,2}(?:batch(?:es)?|lots?|products?)\b"
            r"|potentially\s+(?:affected|impacted)\b)",
            re.IGNORECASE,
        ),
    ),
    Topic(
        check_id="RP003",
        label="investigation closed or concluded without adequate support",
        pattern=re.compile(
            r"\b(?:closed|concluded|closing|concluding)\b[^.;]{0,80}\bwithout\b"
            r"|\bconclusions?\b[^.;]{0,60}\b(?:lack(?:ed|s|ing)?|not|unsupported|inadequate)\b",
            re.IGNORECASE,
        ),
    ),
    Topic(
        check_id="RP006",
        label="out-of-specification (OOS) or other test results invalidated or retested",
        pattern=re.compile(
            r"\binvalidat\w*|\bre-?test(?:ed|ing|s)?\b|\bre-?sampl\w*|\baverag(?:ed|ing)\b",
            re.IGNORECASE,
        ),
        context=_OOS_CONTEXT,
    ),
    Topic(
        check_id="RP007",
        label="corrective and preventive action (CAPA) missing or inadequate",
        pattern=re.compile(
            rf"\b{_FAULT}\b[^.;]{{0,80}}"
            r"\b(?:CAPAs?|corrective\s+(?:and\s+preventive\s+)?actions?|preventive\s+actions?)\b"
            r"|\b(?:CAPAs?|corrective\s+actions?)\s+(?:were|was|are|is)\s+"
            r"(?:not|inadequate|insufficient)\b",
            re.IGNORECASE,
        ),
    ),
)


@dataclass(frozen=True)
class Precedent:
    """One violation in one warning letter where FDA's findings make a red pen check's point."""

    check_id: str  # red pen check, e.g. "RP001"; its topic is in the metadata file
    section: str  # the 21 CFR section heading the violation, e.g. "211.192"
    company: str  # as in FDA's warning-letter listing
    fei: str | None  # the inspected facility's FEI number
    marcs_cms: str | None  # FDA's letter number
    letter_date: str | None  # letter issue date, ISO yyyy-mm-dd
    url: str
    violation: int  # the violation's number in the letter
    excerpt: str  # one sentence of FDA's findings, verbatim


@dataclass(frozen=True)
class PrecedentRun:
    """Every precedent found, plus the counts a reader needs to weigh them."""

    precedents: tuple[Precedent, ...]
    letters_read: int
    letters_in_scope: int  # letters about plants in the chosen country
    country_sources: dict[str, int]  # where each in-scope letter's country came from
    first_letter_date: str | None
    last_letter_date: str | None
    letters_without_numbered_violations: int
    letters_citing_section: int  # in violation parentheses anywhere, as the atlas counts
    letters_with_section_violation: int  # with a numbered violation headed by the section
    letters_by_check: dict[str, int]


def sentences(text: str) -> list[str]:
    """Split text into sentences: exact, stripped substrings of `text`."""
    found = []
    for line in text.splitlines():
        start = 0
        for end in _SENTENCE_END_RE.finditer(line):
            if line[: end.start() + 1].endswith(_ABBREVIATIONS):
                continue
            found.append(line[start : end.end()].strip())
            start = end.end()
        found.append(line[start:].strip())
    return [s for s in found if s]


def findings(violation: Violation) -> str:
    """FDA's findings in a violation: the text after its heading, before FDA's requests."""
    body = violation.passage[len(violation.heading) :]
    end = body.find(_REQUESTS_START)
    return body[:end] if end >= 0 else body


def match_topic(topic: Topic, text: str) -> str | None:
    """The first sentence of `text` that makes the topic's point, or None."""
    if topic.context is not None and not topic.context.search(text):
        return None
    return next((s for s in sentences(text) if topic.pattern.search(s)), None)


def site_fei(facts: LetterFacts) -> str | None:
    return facts.site_fei or (facts.fei_numbers[0] if facts.fei_numbers else None)


def letter_precedents(
    ref: LetterRef,
    facts: LetterFacts,
    violations: Sequence[Violation],
    section: str,
    topics: Sequence[Topic] = TOPICS,
) -> list[Precedent]:
    found = []
    for violation in violations:
        if section not in violation.heading_sections:
            continue
        text = findings(violation)
        for topic in topics:
            excerpt = match_topic(topic, text)
            if excerpt is None:
                continue
            found.append(
                Precedent(
                    check_id=topic.check_id,
                    section=section,
                    company=ref.company,
                    fei=site_fei(facts),
                    marcs_cms=facts.marcs_cms,
                    letter_date=ref.letter_issue_date,
                    url=ref.url,
                    violation=violation.number,
                    excerpt=excerpt,
                )
            )
    return found


def stable_order(precedents: Iterable[Precedent]) -> list[Precedent]:
    """By check, newest letter first, then by URL and violation number."""
    ordered = sorted(precedents, key=lambda p: (p.url, p.violation))
    ordered.sort(key=lambda p: p.letter_date or "", reverse=True)
    ordered.sort(key=lambda p: p.check_id)
    return ordered


def find_precedents(
    letters: Iterable[tuple[LetterRef, str]],
    section: str,
    country: str,
    topics: Sequence[Topic] = TOPICS,
) -> PrecedentRun:
    """Precedents in letters given as (listing row, letter text), with the counts behind them."""
    letters = list(letters)
    found: list[Precedent] = []
    sources: Counter[str] = Counter()
    dates: list[str] = []
    unnumbered = citing = with_violation = 0
    for ref, text in letters:
        facts = parse_letter_text(ref.url, text)
        if facts.country != country:
            continue
        sources[facts.place_source or "unknown"] += 1
        if ref.letter_issue_date:
            dates.append(ref.letter_issue_date)
        violations = find_violations(text)
        unnumbered += not violations
        citing += section in facts.violation_sections
        with_violation += any(section in v.heading_sections for v in violations)
        found.extend(letter_precedents(ref, facts, violations, section, topics))
    by_check = {
        topic.check_id: len({p.url for p in found if p.check_id == topic.check_id})
        for topic in topics
    }
    return PrecedentRun(
        precedents=tuple(stable_order(found)),
        letters_read=len(letters),
        letters_in_scope=sum(sources.values()),
        country_sources=dict(sources.most_common()),
        first_letter_date=min(dates, default=None),
        last_letter_date=max(dates, default=None),
        letters_without_numbered_violations=unnumbered,
        letters_citing_section=citing,
        letters_with_section_violation=with_violation,
        letters_by_check=by_check,
    )


def precedent_metadata(
    run: PrecedentRun,
    scope: str,
    section: str,
    country: str,
    topics: Sequence[Topic] = TOPICS,
) -> dict[str, Any]:
    """What the precedents file covers, stored once next to it. Red pen prints `scope`."""
    return {
        "scope": scope,
        "section": section,
        "country": country,
        "letters_read": run.letters_read,
        "letters_in_scope": run.letters_in_scope,
        "country_sources": run.country_sources,
        "first_letter_date": run.first_letter_date,
        "last_letter_date": run.last_letter_date,
        "letters_without_numbered_violations": run.letters_without_numbered_violations,
        "letters_citing_section": run.letters_citing_section,
        "letters_with_section_violation": run.letters_with_section_violation,
        "topics": {topic.check_id: topic.label for topic in topics},
        "letters_by_check": run.letters_by_check,
        "records": len(run.precedents),
        "generated": (
            "Written by `python -m p192.atlas precedents`; never edit by hand. How and when to "
            "regenerate: docs/decisions/0003-redpen-precedents.md."
        ),
    }
