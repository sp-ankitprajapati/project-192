"""Deterministic checks for what an inspector would question in an investigation report.

Each check is a plain function over the parsed report, so every flag is explainable and
repeatable: the same report always gives the same flags. No AI model is involved. The red pen
is a checklist for a qualified reviewer, not a quality decision.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from p192.atlas.precedents import Precedent
from p192.redpen.precedents import PrecedentSet, load_precedents
from p192.redpen.report import Paragraph, Report

MAJOR = "major"
MINOR = "minor"
_SEVERITY_ORDER = {MAJOR: 0, MINOR: 1}
_EXCERPT_CHARS = 200
_MAX_EVIDENCE = 3

_HUMAN_ERROR = re.compile(
    r"\b(?:human|operator|analyst|personnel|manual)\s+error\b|\bmisread\b|\bcarelessness\b"
    r"|\binattention\b",
    re.IGNORECASE,
)
_RULED_OUT = re.compile(
    r"\bruled\s+out\b|\beliminated\b|\bexcluded\b|\bnot\s+(?:a|the)\s+(?:contributing\s+)?cause\b",
    re.IGNORECASE,
)
_OTHER_BATCHES = re.compile(
    r"\b(?:other|related|previous|preceding|subsequent|additional|same)\s+"
    r"(?:batch(?:es)?|lots?|products?)\b"
    r"|\bimpact\s+on\s+(?:other\s+)?(?:batch(?:es)?|lots?|products?)\b",
    re.IGNORECASE,
)
_CONCLUSION = re.compile(r"\bconclu(?:de|ded|des|sion|sions)\b", re.IGNORECASE)
_TRAINING = re.compile(
    r"\b(?:re-?train\w*|train(?:ed|ing)?|awareness|counsel\w*|brief(?:ed|ing))\b", re.IGNORECASE
)
_SYSTEM_ACTION = re.compile(
    r"\b(?:revis\w*|updat\w*|chang\w*|modif\w*|implement\w*|install\w*|replac\w*|validat\w*"
    r"|requalif\w*|redesign\w*|automat\w*|add(?:ed|s)?|introduc\w*|repair\w*|calibrat\w*"
    r"|alarm\w*|interlock\w*|upgrad\w*)\b",
    re.IGNORECASE,
)
_CAPA_WORDS = re.compile(r"\bCAPA\b|\bcorrective\b|\bpreventive\b", re.IGNORECASE)
_EFFECTIVENESS = re.compile(
    r"\beffectiveness\b|\beffective\s+(?:check|verification|review)\b"
    r"|\bverif\w*\s+(?:that\s+)?the\s+(?:capa|actions?)\b",
    re.IGNORECASE,
)
_OOS = re.compile(r"\bOOS\b|\bout[- ]of[- ]specification\b", re.IGNORECASE)
_SET_ASIDE = re.compile(r"\bre-?test\w*|\bre-?sampl\w*|\binvalidat\w*|\baverag\w*", re.IGNORECASE)
_ASSIGNABLE = re.compile(
    r"\bassignable\s+cause\b"
    r"|\blaboratory\s+error\s+(?:was\s+)?(?:confirmed|identified|established|documented)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Evidence:
    doc_id: str
    paragraph: int | None  # None when the finding is that something is missing
    excerpt: str


@dataclass(frozen=True)
class Flag:
    check_id: str
    severity: str
    title: str
    explanation: str
    question: str  # what the report should answer
    rules: tuple[str, ...]  # ids in p192.redpen.rules.RULES
    evidence: tuple[Evidence, ...]
    # FDA warning letters whose findings make the same point; see p192.redpen.precedents
    precedents: tuple[Precedent, ...] = ()


def _excerpt(text: str) -> str:
    return text if len(text) <= _EXCERPT_CHARS else text[: _EXCERPT_CHARS - 3].rstrip() + "..."


def _quoted(report: Report, paragraphs: Sequence[Paragraph]) -> tuple[Evidence, ...]:
    return tuple(
        Evidence(report.doc_id, p.number, _excerpt(p.text)) for p in paragraphs[:_MAX_EVIDENCE]
    )


def _missing(report: Report, what: str) -> tuple[Evidence, ...]:
    return (Evidence(report.doc_id, None, f"No paragraph mentions {what}."),)


def check_human_error(report: Report) -> list[Flag]:
    scope = report.section("root_cause") or list(report.paragraphs)
    hits = [p for p in scope if _HUMAN_ERROR.search(p.text)]
    if not hits or report.matching(_RULED_OUT):
        return []
    return [
        Flag(
            check_id="RP001",
            severity=MAJOR,
            title="Human error named as the root cause without ruling out other causes",
            explanation=(
                "The report attributes the event to human error but does not show that "
                "equipment, materials, method or process causes were investigated and ruled out."
            ),
            question=(
                "What evidence rules out equipment, materials, method and process causes, and "
                "what about the procedure, design or workload allowed the error?"
            ),
            rules=("ICH-Q10-3.2.2", "21CFR211.192"),
            evidence=_quoted(report, hits),
        )
    ]


def check_other_batches(report: Report) -> list[Flag]:
    if report.matching(_OTHER_BATCHES):
        return []
    return [
        Flag(
            check_id="RP002",
            severity=MAJOR,
            title="No assessment of other batches or products",
            explanation=(
                "21 CFR 211.192 requires the investigation to extend to other batches and "
                "products that may be associated with the failure; this report mentions none."
            ),
            question=(
                "Which other batches and products could share this cause, and what was checked?"
            ),
            rules=("21CFR211.192",),
            evidence=_missing(report, "other batches or products"),
        )
    ]


def check_conclusion(report: Report) -> list[Flag]:
    if report.has_section("conclusion") or report.matching(_CONCLUSION):
        return []
    return [
        Flag(
            check_id="RP003",
            severity=MAJOR,
            title="No written conclusion",
            explanation=(
                "21 CFR 211.192 requires the written record of the investigation to include its "
                "conclusions; this report has no conclusion."
            ),
            question=(
                "What did the investigation conclude about cause, product impact and disposition?"
            ),
            rules=("21CFR211.192",),
            evidence=_missing(report, "a conclusion"),
        )
    ]


def check_training_only_capa(report: Report) -> list[Flag]:
    capa = report.section("capa")
    if not capa or any(_SYSTEM_ACTION.search(p.text) for p in capa):
        return []
    training = [p for p in capa if _TRAINING.search(p.text)]
    if not training:
        return []
    return [
        Flag(
            check_id="RP004",
            severity=MINOR,
            title="CAPA is training only",
            explanation=(
                "Every action in the CAPA section is training or awareness; none changes the "
                "procedure, equipment or process that allowed the event."
            ),
            question="What change to the procedure, equipment or process stops this recurring?",
            rules=("ICH-Q10-3.2.2",),
            evidence=_quoted(report, training),
        )
    ]


def check_effectiveness(report: Report) -> list[Flag]:
    if report.has_section("effectiveness") or report.matching(_EFFECTIVENESS):
        return []
    if not (report.has_section("capa") or report.matching(_CAPA_WORDS)):
        return []  # check_capa_present reports the missing CAPA itself
    return [
        Flag(
            check_id="RP005",
            severity=MINOR,
            title="No check that the CAPA worked",
            explanation=(
                "The report does not say how or when the actions' effectiveness is evaluated."
            ),
            question="What measure, over what period, will show the actions worked?",
            rules=("ICH-Q10-TableII",),
            evidence=_missing(report, "an effectiveness check"),
        )
    ]


def check_oos_set_aside(report: Report) -> list[Flag]:
    if not report.matching(_OOS):
        return []
    set_aside = report.matching(_SET_ASIDE)
    if not set_aside or report.matching(_ASSIGNABLE):
        return []
    return [
        Flag(
            check_id="RP006",
            severity=MAJOR,
            title="OOS result set aside without an assignable cause",
            explanation=(
                "After an out-of-specification result the report retests, resamples, averages "
                "or invalidates, but never documents an assignable cause."
            ),
            question=(
                "What assignable cause was found and documented before the original result was "
                "set aside? If none, where is the full-scale investigation?"
            ),
            rules=("FDA-OOS-2022", "21CFR211.192"),
            evidence=_quoted(report, set_aside),
        )
    ]


def check_capa_present(report: Report) -> list[Flag]:
    if report.has_section("capa") or report.matching(_CAPA_WORDS):
        return []
    return [
        Flag(
            check_id="RP007",
            severity=MINOR,
            title="No corrective or preventive action recorded",
            explanation="The report records no corrective or preventive action or follow-up.",
            question=(
                "What was done to correct this event and prevent recurrence, or why is none needed?"
            ),
            rules=("21CFR211.192", "ICH-Q10-3.2.2"),
            evidence=_missing(report, "corrective or preventive action"),
        )
    ]


CHECKS: tuple[Callable[[Report], list[Flag]], ...] = (
    check_human_error,
    check_other_batches,
    check_conclusion,
    check_training_only_capa,
    check_effectiveness,
    check_oos_set_aside,
    check_capa_present,
)


def review(report: Report, precedents: PrecedentSet | None = None) -> list[Flag]:
    """Run every check; major flags first, then by check id. Each flag carries its precedents
    from the committed precedents file, or from `precedents` when given."""
    found = load_precedents() if precedents is None else precedents
    flags = [
        replace(flag, precedents=found.for_check(flag.check_id))
        for check in CHECKS
        for flag in check(report)
    ]
    return sorted(flags, key=lambda f: (_SEVERITY_ORDER[f.severity], f.check_id))
