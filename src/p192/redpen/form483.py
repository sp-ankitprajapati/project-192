"""Form 483 baselines behind red pen flags: how often FDA investigators record the observation
that matches a flag, nationally, from FDA's yearly "Inspection Observations" file.

`form483.json` is written by `python -m p192.atlas observations --redpen-out` from the saved
file and never edited by hand; decision 0004 says how and when to regenerate it. Which FDA
observation each check corresponds to is a judgment, so it lives here, in code, with the reason.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

DATA_FILE = "form483.json"


@dataclass(frozen=True)
class CheckObservation:
    """The FDA observation (a "Cite ID" in the Drugs tab) that a red pen check corresponds to."""

    cite_id: str
    fit: str  # "matching": FDA's wording states the check's finding; "related": it covers it
    reason: str  # ours, not FDA's


# Cite IDs from the Drugs tab of FDA's FY2021-FY2025 files, all under 21 CFR 211.192; the
# descriptions they rest on are in form483.json ("long_description").
CHECK_OBSERVATIONS = {
    "RP001": CheckObservation(
        "2027",
        "related",
        "naming human error without ruling out other causes is not a thorough review",
    ),
    "RP002": CheckObservation(
        "2028", "matching", "the investigation did not extend to other batches or products"
    ),
    "RP003": CheckObservation(
        "4402", "matching", "the written record lacks the conclusions and follow-up"
    ),
    "RP006": CheckObservation(
        "2027",
        "related",
        "an OOS result is a batch failing a specification, which must be thoroughly reviewed",
    ),
    "RP007": CheckObservation(
        "4402", "related", "corrective and preventive action is the investigation's follow-up"
    ),
}


@dataclass(frozen=True)
class Form483Observation:
    cite_id: str
    reference: str
    short_description: str
    long_description: str
    frequency: int
    rank: int


@dataclass(frozen=True)
class Form483Baseline:
    source: dict[str, Any]  # title, page, file, tab, fiscal_year, counts; see form483.json
    observations: tuple[Form483Observation, ...]

    def for_check(self, check_id: str) -> tuple[CheckObservation, Form483Observation] | None:
        link = CHECK_OBSERVATIONS.get(check_id)
        if link is None:
            return None
        found = next((o for o in self.observations if o.cite_id == link.cite_id), None)
        return (link, found) if found else None


def parse_form483(data: dict[str, Any]) -> Form483Baseline:
    keep = Form483Observation.__dataclass_fields__
    observations = tuple(
        Form483Observation(**{k: v for k, v in row.items() if k in keep})
        for row in data["observations"]
    )
    return Form483Baseline(source=dict(data["source"]), observations=observations)


@cache
def load_form483() -> Form483Baseline:
    """The committed baseline, read once from this package's data file."""
    text = resources.files("p192.redpen").joinpath(DATA_FILE).read_text(encoding="utf-8")
    return parse_form483(json.loads(text))
