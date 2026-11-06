"""Red pen command line: critique de-identified investigation reports (Markdown or text).

uv run python -m p192.redpen report.md            # readable flags
uv run python -m p192.redpen report.md --json     # machine-readable
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from p192.redpen.checks import Flag, review
from p192.redpen.report import Report, load_report
from p192.redpen.rules import RULES

DISCLAIMER = (
    "Red pen v0 is a deterministic checklist for a qualified reviewer. It does not approve, "
    "reject or close anything."
)


def format_text(report: Report, flags: list[Flag]) -> str:
    majors = sum(f.severity == "major" for f in flags)
    lines = [
        f"Red pen: {report.doc_id}, {len(report.paragraphs)} paragraphs, "
        f"{len(flags)} flag(s) ({majors} major, {len(flags) - majors} minor)"
    ]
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
    if not flags:
        lines += ["", "No flags: none of the v0 checks fired. This is not a sign-off."]
    lines += ["", DISCLAIMER]
    return "\n".join(lines)


def to_json(report: Report, flags: list[Flag]) -> dict[str, object]:
    used = sorted({rule_id for flag in flags for rule_id in flag.rules})
    return {
        "doc_id": report.doc_id,
        "paragraphs": len(report.paragraphs),
        "flags": [asdict(flag) for flag in flags],
        "rules": {rule_id: asdict(RULES[rule_id]) for rule_id in used},
        "disclaimer": DISCLAIMER,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m p192.redpen",
        description="Flag what an inspector would question in an investigation report.",
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Markdown or text reports")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)

    results = []
    for path in args.paths:
        report = load_report(path)
        flags = review(report)
        results.append(to_json(report, flags) if args.json else format_text(report, flags))
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print("\n\n".join(str(r) for r in results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
