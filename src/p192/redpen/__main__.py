"""Red pen command line: critique de-identified investigation reports (Markdown or text).

uv run python -m p192.redpen report.md            # readable flags
uv run python -m p192.redpen report.md --json     # machine-readable
uv run python -m p192.redpen report.md --second-reader  # add LLM suggestions (decision 0009)
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from p192.atlas.precedents import Precedent
from p192.redpen.checks import Flag, review
from p192.redpen.form483 import Form483Baseline, load_form483
from p192.redpen.history import (
    HistoryError,
    PlantHistory,
    flag_json,
    flag_lines,
    load_history,
    summary_lines,
)
from p192.redpen.precedents import PrecedentSet, load_precedents
from p192.redpen.report import Report, load_report
from p192.redpen.rules import RULES

DISCLAIMER = (
    "Red pen v0 is a deterministic checklist for a qualified reviewer. It does not approve, "
    "reject or close anything."
)
PRECEDENT_NOTE = (
    "Precedent counts are lower bounds: letters whose findings match a fixed wording pattern, "
    "each match checked by hand (docs/decisions/0003-redpen-precedents.md)."
)
FORM483_NOTE = (
    "Form 483 counts are national totals from FDA's electronic inspection tools, which FDA says "
    "miss 483s prepared by hand (docs/decisions/0004-redpen-form483-baseline.md)."
)


# Words that make a precedent the best example for a check's own finding; the first precedent
# containing one is shown. RP001 is about human error, so a letter naming it is the best example.
EXAMPLE_WORDS = {
    "RP001": ("human error", "analyst error", "operator error", "sample preparation error"),
}
# Checks whose precedents make a related point, not the check's own finding: RP003 flags a
# missing written conclusion, while the letters criticise conclusions without support.
RELATED_PRECEDENTS = frozenset({"RP003"})


def pick_example(flag: Flag, shown: set[str]) -> Precedent | None:
    """The precedent to quote under a flag: one not quoted under another flag of the same report,
    preferring one that names the check's own finding; otherwise the newest letter's."""
    fresh = [p for p in flag.precedents if p.excerpt not in shown] or list(flag.precedents)
    words = EXAMPLE_WORDS.get(flag.check_id, ())
    preferred = [p for p in fresh if any(word in p.excerpt.lower() for word in words)]
    candidates = preferred or fresh
    return candidates[0] if candidates else None


def precedent_lines(flag: Flag, found: PrecedentSet, shown: set[str] | None = None) -> list[str]:
    """The flag's FDA precedent: a count with its scope beside it, and one example. `shown`
    collects the sentences already quoted in this report, so no sentence is quoted twice."""
    shown = set() if shown is None else shown
    scope = found.scope
    if flag.check_id not in scope.topics:
        rules = " and ".join(RULES[rule_id].citation for rule_id in flag.rules)
        return [
            f"  FDA precedent: none in v1. Precedents are linked only to checks that rest on "
            f"21 CFR {scope.section}; this one rests on {rules}."
        ]
    count = (
        f"{found.letters(flag.check_id)} of {scope.letters_with_section_violation} letters "
        f"that cite 21 CFR {scope.section} as a numbered violation"
    )
    label = " on a related point" if flag.check_id in RELATED_PRECEDENTS else ""
    topic = scope.topics[flag.check_id]
    lines = [f"  FDA precedent{label} ({topic}): {count}. Scope: {scope.scope}."]
    example = pick_example(flag, shown)
    if example is not None:
        shown.add(example.excerpt)
        p = example
        lines.append(
            f"  E.g. {p.company} (FEI {p.fei or 'not given'}), MARCS-CMS {p.marcs_cms}, "
            f'{p.letter_date}, violation {p.violation}: "{p.excerpt}" {p.url}'
        )
    return lines


def form483_lines(flag: Flag, baseline: Form483Baseline) -> list[str]:
    """How often FDA records the matching Form 483 observation nationally, with its source."""
    found = baseline.for_check(flag.check_id)
    if found is None:
        return []
    link, o = found
    src = baseline.source
    kind = str(src["tab"]).lower().rstrip("s")  # "Drugs" tab -> "drug"
    issued = src["form_483s_issued"] or "an unstated number of"
    name = f'FDA cite {o.cite_id} "{o.short_description}" ({o.reference})'
    return [
        f"  Form 483 baseline ({link.fit} observation): {name}, cited {o.frequency} times in "
        f"FY{src['fiscal_year']}, rank {o.rank} of {src['observation_types']} {kind} observation "
        f"types. Why it fits: {link.reason}.",
        f"  Source: {src['title']}, {src['tab']} tab: {issued} {kind} 483s in FDA's system, "
        f"inspections ending {src['inspections_window']}. {src['file']}",
    ]


def format_text(
    report: Report,
    flags: list[Flag],
    found: PrecedentSet | None = None,
    baseline: Form483Baseline | None = None,
    history: PlantHistory | None = None,
    atlas_dir: Path | None = None,
) -> str:
    found = load_precedents() if found is None else found
    baseline = load_form483() if baseline is None else baseline
    shown: set[str] = set()  # precedent sentences already quoted in this report
    majors = sum(f.severity == "major" for f in flags)
    lines = [
        f"Red pen: {report.doc_id}, {len(report.paragraphs)} paragraphs, "
        f"{len(flags)} flag(s) ({majors} major, {len(flags) - majors} minor)"
    ]
    if history is not None:
        lines += summary_lines(history, atlas_dir or Path("."))
    for flag in flags:
        lines += ["", f"[{flag.severity.upper()}] {flag.check_id} {flag.title}"]
        lines.append(f"  Why: {flag.explanation}")
        for ev in flag.evidence:
            where = f"paragraph {ev.paragraph}" if ev.paragraph else "whole report"
            lines.append(f"  Evidence ({ev.doc_id}, {where}): {ev.excerpt}")
        lines.append(f"  Question: {flag.question}")
        for rule_id in flag.rules:
            rule = RULES[rule_id]
            lines.append(f"  Rule: {rule.citation}, {rule.title}. {rule.url}")
        lines += precedent_lines(flag, found, shown)
        lines += form483_lines(flag, baseline)
        if history is not None:
            lines += flag_lines(flag.check_id, history)
    if not flags:
        lines += ["", "No flags: none of the v0 checks fired. This is not a sign-off."]
    if any(flag.check_id in found.scope.topics for flag in flags):
        lines += ["", PRECEDENT_NOTE]
    if any(baseline.for_check(flag.check_id) for flag in flags):
        lines += ["", FORM483_NOTE]
    lines += ["", DISCLAIMER]
    return "\n".join(lines)


def _form483_json(flag: Flag, baseline: Form483Baseline) -> dict[str, object] | None:
    found = baseline.for_check(flag.check_id)
    if found is None:
        return None
    link, observation = found
    return {"fit": link.fit, "reason": link.reason, **asdict(observation)}


def to_json(
    report: Report,
    flags: list[Flag],
    found: PrecedentSet | None = None,
    baseline: Form483Baseline | None = None,
    history: PlantHistory | None = None,
) -> dict[str, object]:
    found = load_precedents() if found is None else found
    baseline = load_form483() if baseline is None else baseline
    used = sorted({rule_id for flag in flags for rule_id in flag.rules})
    return {
        "doc_id": report.doc_id,
        "paragraphs": len(report.paragraphs),
        "flags": [
            {
                **asdict(flag),
                "form483": _form483_json(flag, baseline),
                "plant_history": flag_json(flag.check_id, history) if history else None,
            }
            for flag in flags
        ],
        # the plant named with --fei, as the atlas files describe it; None without --fei
        "plant_history": asdict(history) if history else None,
        "rules": {rule_id: asdict(RULES[rule_id]) for rule_id in used},
        # what every flag's precedents are drawn from; counts are distinct letter URLs
        "precedent_scope": found.scope.as_dict(),
        "precedent_note": PRECEDENT_NOTE,
        # the national Form 483 counts behind each flag's "form483" entry
        "form483_source": baseline.source,
        "form483_note": FORM483_NOTE,
        "disclaimer": DISCLAIMER,
    }


def second_reading(report):
    from p192.redpen.evaluate import CACHE_DIR
    from p192.redpen.second_reader import cached, provider, read, transport_for

    return read(report, cached(transport_for(provider()), CACHE_DIR))


def second_reader_lines(reading, flags: list[Flag]) -> list[str]:
    """LLM suggestions the checklist did not raise, each with its verified quote."""
    from p192.redpen.second_reader import QUESTIONS

    raised = {f.check_id for f in flags}
    extra = [f for f in reading.findings if f.check_id not in raised]
    lines = [
        f"Second reader ({reading.model}): suggestions for the reviewer, not findings",
        "-" * 72,
    ]
    if not extra:
        lines.append("No issues beyond the checklist's flags.")
    for f in extra:
        where = f'paragraph {f.paragraph}: "{f.quote}"' if f.paragraph else "nothing in the report"
        lines += [f"[{f.check_id}] {QUESTIONS[f.check_id]}", f"  Evidence: {where}"]
        if f.reason:
            lines.append(f"  Model's reason: {f.reason}")
    agreed = sorted(raised & reading.check_ids)
    if agreed:
        lines.append(f"Also raised by the checklist: {', '.join(agreed)}")
    if reading.rejected:
        lines.append(f"{len(reading.rejected)} model item(s) dropped: evidence did not check out.")
    return lines


def second_reader_json(reading, flags: list[Flag]) -> dict[str, object]:
    raised = {f.check_id for f in flags}
    return {
        "model": reading.model,
        "label": "LLM suggestions for a qualified reviewer, not findings",
        "findings": [
            {**asdict(f), "checklist_agrees": f.check_id in raised} for f in reading.findings
        ],
        "dropped": list(reading.rejected),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m p192.redpen",
        description="Flag what an inspector would question in an investigation report.",
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Markdown or text reports")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.add_argument("--fei", help="the plant's FEI, to compare with its FDA history")
    parser.add_argument(
        "--atlas",
        type=Path,
        default=Path("data/processed"),
        help="folder with the atlas's sites.jsonl and form483_citations.jsonl "
        "(for example india/ on the atlas-data branch)",
    )
    parser.add_argument(
        "--second-reader",
        action="store_true",
        help="also ask the LLM second reader (needs P192_ANTHROPIC_API_KEY or "
        "P192_GEMINI_API_KEY; reports must be de-identified, because they are sent to the "
        "model provider)",
    )
    args = parser.parse_args(argv)

    history = None
    if args.fei:
        try:
            history = load_history(args.atlas, args.fei)
        except HistoryError as err:
            print(f"cannot read the plant's history: {err}", file=sys.stderr)
            return 1
    results = []
    for path in args.paths:
        report = load_report(path)
        flags = review(report)
        reading = second_reading(report) if args.second_reader else None
        if args.json:
            result = to_json(report, flags, history=history)
            if reading is not None:
                result["second_reader"] = second_reader_json(reading, flags)
            results.append(result)
        else:
            text = format_text(report, flags, history=history, atlas_dir=args.atlas)
            if reading is not None:
                text += "\n\n" + "\n".join(second_reader_lines(reading, flags))
            results.append(text)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print("\n\n".join(str(r) for r in results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
