"""FDA warning-letter precedents behind red pen flags, read from the committed precedents file.

`precedents.jsonl` (one record per letter, violation and check) and `precedents.meta.json`
(what the letters are, stored once) are written by `python -m p192.atlas precedents` and never
edited by hand; decision 0003 says how and when to regenerate them. Reading them needs no
network, so the red pen stays offline and deterministic.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

from p192.atlas.precedents import Precedent

DATA_FILE = "precedents.jsonl"
META_FILE = "precedents.meta.json"


@dataclass(frozen=True)
class PrecedentScope:
    scope: str  # printed next to every count, e.g. "FDA warning letters to Indian drug plants..."
    section: str  # the 21 CFR section the precedents' violations are headed by
    letters_in_scope: int
    letters_with_section_violation: int  # the denominator of every count shown
    topics: dict[str, str]  # check id -> topic label; checks not listed get no precedents

    def as_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "section": self.section,
            "letters_in_scope": self.letters_in_scope,
            "letters_with_section_violation": self.letters_with_section_violation,
            "topics": dict(self.topics),
        }


@dataclass(frozen=True)
class PrecedentSet:
    scope: PrecedentScope
    records: tuple[Precedent, ...]

    def for_check(self, check_id: str) -> tuple[Precedent, ...]:
        return tuple(p for p in self.records if p.check_id == check_id)

    def letters(self, check_id: str) -> int:
        return len({p.url for p in self.for_check(check_id)})


def parse_precedents(meta: dict[str, Any], lines: list[str]) -> PrecedentSet:
    scope = PrecedentScope(
        scope=meta["scope"],
        section=meta["section"],
        letters_in_scope=meta["letters_in_scope"],
        letters_with_section_violation=meta["letters_with_section_violation"],
        topics=dict(meta["topics"]),
    )
    records = tuple(Precedent(**json.loads(line)) for line in lines if line.strip())
    return PrecedentSet(scope=scope, records=records)


@cache
def load_precedents() -> PrecedentSet:
    """The committed precedents, read once from this package's data files."""
    package = resources.files("p192.redpen")
    meta = json.loads(package.joinpath(META_FILE).read_text(encoding="utf-8"))
    lines = package.joinpath(DATA_FILE).read_text(encoding="utf-8").splitlines()
    return parse_precedents(meta, lines)
