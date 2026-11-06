"""Split a warning letter's text into its numbered violations.

FDA lists each violation as a numbered paragraph ("1. Your firm failed to ... (21 CFR 211.192).")
followed by the investigators' findings, FDA's view of the firm's response and what to send
back. Checked on the 55 letters of run 42180018472, FDA's search for "India" (branch
`atlas/run-5`):

- A violation heading continues the numbering (1, 2, 3, ...) and either cites a rule in
  parentheses or opens like FDA's headings do ("Your firm failed", "Failure to", "Your quality
  ..."). This skips the numbered sub-lists inside some violations (Intas, July 2023; Indoco
  2024).
- Sub-findings can cite rules of their own: Kenil (2025) cites 21 CFR 211.192 only inside its
  quality-unit violation, headed 21 CFR 211.22. `heading_sections` and `sections` keep the two
  apart.
- A violation runs until the next heading. The last one runs until the first of the letter's
  closing sections ("Data Integrity Remediation", "CGMP Consultant Recommended", "Conclusion",
  ...), listed in `_CLOSING_SECTION_RE` from the headings those 55 letters use.
- Three letters (Jagsonpal 2025, Madhu Instruments 2024, Velocity Pharma 2024) have no
  numbered violations and give an empty list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from p192.atlas.cfr import find_violation_citations, unique_in_order

_NUMBERED_RE = re.compile(r"(?m)^[ \t]*(?P<number>\d{1,2})\.[ \t]+(?=\S)")
_HEADING_LEAD_RE = re.compile(r"(?:Your firm|Failure\b|Your quality|Your QU\b)")
_CLOSING_SECTION_RE = re.compile(
    r"(?m)^[ \t]*(?:"
    r"Conclusion|CGMP Consultant\b[^\n]*|Data Integrity Remediation|Additional API CGMP Guidance"
    r"|Ineffective Quality Systems?|Quality Systems?|Quality Unit Authority"
    r"|Repeat (?:Observations|Violations|Deviations) at [^\n]*|Drug Recall[^\n]*"
    r"|Delay in Drug Product Recall|Drug Production [^\n]*|Production Suspended[^\n]*"
    r"|Field Alert Reporting Violations|Responsibilities (?:as a Contractor|of a Contract [^\n]*)"
    r"|Use of Contract Manufacturers|Cosmetics Manufactured [^\n]*|Unapproved New Drug[^\n]*"
    r"|Drug Registration Violation|Drug Listing Violations|Other Inspectional Findings"
    r"|Access to Information During Inspection|Delay, Deny[^\n]*"
    r"|Reformulation to No Longer Use Talc[^\n]*|Quality Specifications Regarding Talc"
    r"|Concerns with CGMP records|Violations of the Federal Food[^\n]*"
    r")[ \t]*$"
)


@dataclass(frozen=True)
class Violation:
    number: int  # as numbered in the letter
    heading: str  # the numbered paragraph, without its number
    heading_sections: tuple[str, ...]  # 21 CFR sections cited in the heading, e.g. ("211.192",)
    # every 21 CFR section cited in parentheses anywhere in the passage: the heading's, plus
    # those of sub-findings such as a quality-unit violation listing "(21 CFR 211.192)"
    sections: tuple[str, ...]
    passage: str  # heading plus findings, response and requests, up to the next violation
    start: int  # character offset of the number in the letter text


def _paragraph_at(text: str, start: int) -> str:
    end = text.find("\n", start)
    return text[start : end if end >= 0 else len(text)].strip()


def _sections(text: str) -> tuple[str, ...]:
    return tuple(unique_in_order(c.section_key for c in find_violation_citations(text)))


def find_violations(text: str) -> list[Violation]:
    """The letter's numbered violations, in order. Empty when the letter numbers none."""
    heads: list[tuple[int, int, int]] = []  # (number, start of number, start of heading)
    for match in _NUMBERED_RE.finditer(text):
        number = int(match.group("number"))
        if number != len(heads) + 1:
            continue
        heading = _paragraph_at(text, match.end())
        if _HEADING_LEAD_RE.match(heading) or find_violation_citations(heading):
            heads.append((number, match.start("number"), match.end()))
    violations = []
    for i, (number, start, body) in enumerate(heads):
        if i + 1 < len(heads):
            end = heads[i + 1][1]
        else:
            closing = _CLOSING_SECTION_RE.search(text, body)
            end = closing.start() if closing else len(text)
        heading = _paragraph_at(text, body)
        passage = text[body:end].strip()
        violations.append(
            Violation(
                number=number,
                heading=heading,
                heading_sections=_sections(heading),
                sections=_sections(passage),
                passage=passage,
                start=start,
            )
        )
    return violations
