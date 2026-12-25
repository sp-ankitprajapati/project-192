"""Score the checklist, the LLM second reader and both together on labelled reports.

Each report in the eval folder starts with a comment naming the flags a careful reviewer
expects, for example `<!-- SYNTHETIC eval report, invented. expected: RP001, RP004 -->`.
The set is small and written by us, with deliberate paraphrases and negations; it measures
robustness to wording, not accuracy on real plant reports.

    python -m p192.redpen.evaluate                 # checklist only, offline
    python -m p192.redpen.evaluate --llm           # adds the second reader (needs a key)
    python -m p192.redpen.evaluate --llm --out docs/runs/redpen-eval.md
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from p192.redpen.checks import review
from p192.redpen.report import Report, load_report
from p192.redpen.second_reader import (
    QUESTIONS,
    SecondReading,
    Transport,
    cached,
    provider,
    read,
    transport_for,
)

EVAL_DIR = Path("tests/fixtures/synthetic/eval")
CACHE_DIR = Path("data/processed/second_reader_cache")
CHECK_IDS = tuple(QUESTIONS)
_EXPECTED = re.compile(r"expected:\s*([A-Za-z0-9 ,]*?)\s*-->")


@dataclass(frozen=True)
class Case:
    name: str
    report: Report
    expected: frozenset[str]


def load_cases(folder: Path = EVAL_DIR) -> list[Case]:
    cases = []
    for path in sorted(folder.glob("*.md")):
        match = _EXPECTED.search(path.read_text(encoding="utf-8"))
        if not match:
            raise ValueError(f"{path} has no 'expected:' label")
        labels = {x.strip().upper() for x in match.group(1).split(",") if x.strip()}
        labels.discard("NONE")
        unknown = labels - set(CHECK_IDS)
        if unknown:
            raise ValueError(f"{path}: unknown labels {sorted(unknown)}")
        cases.append(Case(path.stem, load_report(path), frozenset(labels)))
    return cases


def checklist_ids(report: Report) -> frozenset[str]:
    return frozenset(f.check_id for f in review(report))


@dataclass(frozen=True)
class Score:
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def score(pairs: Iterable[tuple[frozenset[str], frozenset[str]]], only: str | None = None) -> Score:
    tp = fp = fn = 0
    for expected, predicted in pairs:
        if only:
            expected, predicted = expected & {only}, predicted & {only}
        tp += len(expected & predicted)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
    return Score(tp, fp, fn)


def run(
    cases: list[Case], reader: Callable[[Report], SecondReading] | None
) -> tuple[dict[str, list[tuple[frozenset[str], frozenset[str]]]], list[str]]:
    systems: dict[str, list[tuple[frozenset[str], frozenset[str]]]] = {"checklist": []}
    notes: list[str] = []
    if reader:
        systems["second reader"] = []
        systems["checklist + second reader"] = []
    for case in cases:
        rules = checklist_ids(case.report)
        systems["checklist"].append((case.expected, rules))
        if reader:
            reading = reader(case.report)
            systems["second reader"].append((case.expected, reading.check_ids))
            systems["checklist + second reader"].append((case.expected, rules | reading.check_ids))
            notes += [f"{case.name}: dropped {why}" for why in reading.rejected]
    return systems, notes


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def to_markdown(cases: list[Case], systems: dict, notes: list[str], model: str | None) -> str:
    positives = sum(len(c.expected) for c in cases)
    lines = [
        "# Red pen evaluation",
        "",
        f"{len(cases)} synthetic labelled reports, {positives} expected flags"
        + (f"; second reader model `{model}`." if model else "; checklist only."),
        "",
        "| System | Precision | Recall | F1 | TP | FP | FN |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, pairs in systems.items():
        s = score(pairs)
        lines.append(
            f"| {name} | {_pct(s.precision)} | {_pct(s.recall)} | {s.f1:.2f} "
            f"| {s.tp} | {s.fp} | {s.fn} |"
        )
    lines += ["", "Recall by check (expected flags caught):", ""]
    header = "| Check | Expected | " + " | ".join(systems) + " |"
    lines += [header, "| --- | --- | " + " | ".join("---" for _ in systems) + " |"]
    for check_id in CHECK_IDS:
        expected = sum(check_id in c.expected for c in cases)
        cells = []
        for pairs in systems.values():
            s = score(pairs, only=check_id)
            cells.append(f"{s.tp} caught, {s.fp} false")
        lines.append(f"| {check_id} | {expected} | " + " | ".join(cells) + " |")
    lines += ["", "Per report (expected → predicted):", ""]
    for i, case in enumerate(cases):
        got = "; ".join(
            f"{name}: {','.join(sorted(pairs[i][1])) or 'none'}" for name, pairs in systems.items()
        )
        lines.append(f"- {case.name}: {','.join(sorted(case.expected)) or 'none'} → {got}")
    if notes:
        lines += ["", "Second-reader items dropped by validation:", ""]
        lines += [f"- {n}" for n in notes]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m p192.redpen.evaluate", description=__doc__)
    parser.add_argument("--folder", type=Path, default=EVAL_DIR)
    parser.add_argument("--llm", action="store_true", help="also run the LLM second reader")
    parser.add_argument(
        "--model", help="model id (default: P192_MODEL, else the provider's default model)"
    )
    parser.add_argument("--out", type=Path, help="write the Markdown report here too")
    args = parser.parse_args(argv)

    cases = load_cases(args.folder)
    reader = None
    model = None
    if args.llm:
        transport: Transport = cached(transport_for(provider()), CACHE_DIR)
        model = read(cases[0].report, transport, args.model).model

        def reader(report: Report) -> SecondReading:
            return read(report, transport, args.model)

    systems, notes = run(cases, reader)
    text = to_markdown(cases, systems, notes, model)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
