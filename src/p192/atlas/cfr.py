"""Find Code of Federal Regulations (CFR) sections and ICH guideline references in text.

Examples the extractor understands (see tests/atlas/test_cfr.py):

- "21 CFR 211.192", "21 C.F.R. § 211.22(d)", "(21 CFR 211.84(d)(1))"
- lists that share one "21 CFR": "21 CFR 211.165(a) and 211.192",
  "21 CFR 211.67(a), 211.67(b), and 211.182"
- a bare "§ 211.192" (assumed to be Title 21, which is FDA's title)

Mentions of whole parts ("21 CFR parts 210 and 211") are not sections and are ignored.
Paragraph-only continuations ("211.84(d)(1) and (2)") keep only the first, fully written citation.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

_CFR = r"C\.?\s?F\.?\s?R\.?"
_TITLE_RE = re.compile(rf"\b(?P<title>\d{{1,2}})\s*{_CFR}(?=[\s§])", re.IGNORECASE)
_PARAS = r"(?P<paras>(?:\([a-zA-Z0-9]{1,5}\))*)"
_SECTION_RE = re.compile(
    r"\s*(?:§+\s*|sections?\s+)?"
    rf"(?P<part>\d{{1,4}})\.(?P<section>\d{{1,4}}[a-z]?)(?!\d)(?!\.\d){_PARAS}",
    re.IGNORECASE,
)
_JOINER_RE = re.compile(
    rf"\s*(?:,|;|\band\b|\bor\b|&)\s*(?:and\s+|or\s+)?(?:\d{{1,2}}\s*{_CFR}\s*)?",
    re.IGNORECASE,
)
_BARE_SECTION_RE = re.compile(
    rf"§+\s*(?P<part>\d{{3}})\.(?P<section>\d{{1,4}}[a-z]?)(?!\d)(?!\.\d){_PARAS}"
)
# FDA ends each numbered violation with the rule it breaks, in parentheses: "... (21 CFR 211.192)."
# One real letter left the parenthesis open ("(21 CFR 211.42(c)(10). Your ..."), so the end of
# the sentence also closes it.
_VIOLATION_PAREN_RE = re.compile(
    rf"\(\s*\d{{1,2}}\s*{_CFR}\s*(?:[^().]|\.(?!\s)|\([^()]*\))*(?:\)|(?=\.(?:\s|$)))",
    re.IGNORECASE,
)
_ICH_RE = re.compile(
    r"\bICH\s+(?P<code>[QEMS]\d{1,2}[A-Z]?)(?:\s*\((?P<rev>R\d)\))?", re.IGNORECASE
)

FDA_TITLE = 21


@dataclass(frozen=True)
class CfrCitation:
    title: int
    part: int
    section: str
    paragraphs: str  # e.g. "(d)(1)"; empty when the citation names the whole section
    start: int  # character offset of the part number in the source text

    @property
    def section_key(self) -> str:
        """Section without paragraphs, e.g. "211.84"."""
        return f"{self.part}.{self.section}"

    @property
    def key(self) -> str:
        """Section with paragraphs as written, e.g. "211.84(d)(1)"."""
        return f"{self.part}.{self.section}{self.paragraphs}"

    def __str__(self) -> str:
        return f"{self.title} CFR {self.key}"


@dataclass(frozen=True)
class IchReference:
    code: str  # e.g. "Q7", "Q9(R1)"
    start: int


def _citation(title: int, match: re.Match[str]) -> CfrCitation:
    return CfrCitation(
        title=title,
        part=int(match.group("part")),
        section=match.group("section").lower(),
        paragraphs=match.group("paras") or "",
        start=match.start("part"),
    )


def find_cfr_citations(text: str) -> list[CfrCitation]:
    """All CFR section citations in reading order, one per occurrence."""
    found: dict[int, CfrCitation] = {}
    for title_match in _TITLE_RE.finditer(text):
        title = int(title_match.group("title"))
        first = _SECTION_RE.match(text, title_match.end())
        if first is None:
            continue
        found.setdefault(first.start("part"), _citation(title, first))
        pos = first.end()
        while (joiner := _JOINER_RE.match(text, pos)) and joiner.end() > pos:
            following = _SECTION_RE.match(text, joiner.end())
            if following is None:
                break
            found.setdefault(following.start("part"), _citation(title, following))
            pos = following.end()
    for bare in _BARE_SECTION_RE.finditer(text):
        found.setdefault(bare.start("part"), _citation(FDA_TITLE, bare))
    return [found[start] for start in sorted(found)]


def find_violation_citations(text: str) -> list[CfrCitation]:
    """Citations inside "(21 CFR ...)" parentheses: the rules FDA says each violation breaks.

    Leaves out mentions in running text, such as the standard advice to hire "a consultant
    qualified as set forth in 21 CFR 211.34", which would otherwise top every count.
    """
    spans = [match.span() for match in _VIOLATION_PAREN_RE.finditer(text)]
    return [c for c in find_cfr_citations(text) if any(a <= c.start < b for a, b in spans)]


def find_ich_references(text: str) -> list[IchReference]:
    """ICH guideline mentions such as "ICH Q7" or "ICH Q9(R1)", in reading order."""
    refs = []
    for match in _ICH_RE.finditer(text):
        code = match.group("code").upper()
        if match.group("rev"):
            code += f"({match.group('rev').upper()})"
        refs.append(IchReference(code=code, start=match.start()))
    return refs


def section_counts(citations: Iterable[CfrCitation]) -> Counter[str]:
    return Counter(c.section_key for c in citations)


def unique_in_order(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))
