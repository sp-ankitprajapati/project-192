"""FDA Data Dashboard API: Form 483 citations per inspection (decision 0005).

Access needs credentials that FDA issues to a person: set FDA_DASHBOARD_USER (the registered
email) and FDA_DASHBOARD_KEY in the environment; in the atlas-run workflow they come from
repository secrets. Requests are POST with a JSON body, and FDA returns at most 5,000 rows per
response. Documented at https://datadashboard.fda.gov/oii/api/index.htm (read 2026-11-06).

Checked on the first real run (atlas-weekly 42208549288, 2026-11-06): the CountryName filter
works; ActCFRNumber reads like "21 CFR 211.194(a)(2)"; State is empty for Indian plants while City
is given; ProgramArea includes "Drugs"; CitationID is the same ID as "Cite ID" in FDA's yearly
Inspection Observations files; the API host's robots.txt does not stop us.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from p192.atlas.cfr import find_cfr_citations
from p192.common.http import PoliteClient, Response

API_DOCS = "https://datadashboard.fda.gov/oii/api/index.htm"
API_BASE = "https://api-datadashboard.fda.gov/v1"
CITATIONS_URL = f"{API_BASE}/inspections_citations"
USER_ENV = "FDA_DASHBOARD_USER"
KEY_ENV = "FDA_DASHBOARD_KEY"
MAX_ROWS = 5000
# FDA's "statuscode" in the reply body: 400 means success, 412 no results (documented values)
SUCCESS = 400
NO_RESULTS = 412
CITATION_COLUMNS = (
    "InspectionID",
    "FEINumber",
    "LegalName",
    "City",
    "State",
    "CountryName",
    "InspectionEndDate",
    "FiscalYear",
    "ProgramArea",
    "CitationID",
    "ActCFRNumber",
    "ShortDescription",
    "LongDescription",
)


class DashboardError(Exception):
    """FDA's API refused the request; the message is FDA's, plus any details it gave."""

    def __init__(self, statuscode: object, message: str, details: Mapping[str, Any] | None = None):
        extra = f" {dict(details)}" if details else ""
        super().__init__(f"statuscode {statuscode}: {message}{extra}")
        self.statuscode = statuscode


@dataclass(frozen=True)
class Credentials:
    user: str
    key: str

    def headers(self) -> dict[str, str]:
        return {"Authorization-User": self.user, "Authorization-Key": self.key}

    def __repr__(self) -> str:  # never show the key, in logs or tracebacks
        return f"Credentials(user={self.user!r}, key=<hidden>)"


@dataclass(frozen=True)
class Citation:
    inspection_id: str
    fei: str
    firm: str
    city: str | None
    state: str | None
    country: str | None
    inspection_end_date: str | None  # YYYY-MM-DD, as FDA returns dates
    fiscal_year: int | None
    program_area: str | None
    citation_id: str
    reference: str  # FDA's ActCFRNumber, as given
    section: str | None  # "211.192" when the reference is a 21 CFR section
    short_description: str
    long_description: str


@dataclass(frozen=True)
class CitationPull:
    citations: list[Citation]
    total: int | None  # FDA's count of matching rows, from the first page
    fetched_at: str | None  # when FDA answered: the oldest page's time (cached pages keep theirs)


def credentials_from_env(env: Mapping[str, str] = os.environ) -> Credentials | None:
    user, key = env.get(USER_ENV, "").strip(), env.get(KEY_ENV, "").strip()
    return Credentials(user, key) if user and key else None


def citations_request(
    filters: Mapping[str, list[Any]], start: int, rows: int, with_total: bool
) -> dict[str, Any]:
    """One page of citations, newest inspections first. FDA's `start` counts from 1."""
    body: dict[str, Any] = {
        "columns": list(CITATION_COLUMNS),
        "filters": dict(filters),
        "sort": "InspectionEndDate",
        "sortorder": "DESC",
        "start": start,
        "rows": rows,
    }
    if with_total:  # FDA recommends asking for the total on the first page only
        body["returntotalcount"] = True
    return body


def check_reply(response: Response) -> None:
    """Raise DashboardError unless FDA says success or "no results"; rejected replies are not
    cached (see PoliteClient.post_json)."""
    try:
        payload = json.loads(response.text())
    except json.JSONDecodeError as err:
        raise DashboardError(f"HTTP {response.status}", "reply is not JSON") from err
    if not isinstance(payload, dict):
        raise DashboardError(f"HTTP {response.status}", "reply is not a JSON object")
    code = payload.get("statuscode")
    if code in (SUCCESS, NO_RESULTS):
        return
    known = {"statuscode", "message", "result", "resultcount", "totalrecordcount"}
    details = {k: v for k, v in payload.items() if k not in known}
    status = code if code is not None else f"HTTP {response.status}"
    raise DashboardError(status, str(payload.get("message", "")), details)


def parse_citations(payload: Mapping[str, Any]) -> tuple[list[Citation], int | None]:
    """The page's citations and, when FDA sent it, the total number of matching rows."""
    if payload.get("statuscode") == NO_RESULTS:
        return [], 0
    rows = payload.get("result") or []
    total = payload.get("totalrecordcount")
    return [citation_from_row(row) for row in rows], total if isinstance(total, int) else None


def citation_from_row(row: Mapping[str, Any]) -> Citation:
    reference = _text(row.get("ActCFRNumber")) or ""
    citations = find_cfr_citations(reference)
    year = _text(row.get("FiscalYear"))
    return Citation(
        inspection_id=_text(row.get("InspectionID")) or "",
        fei=_text(row.get("FEINumber")) or "",
        firm=_text(row.get("LegalName")) or "",
        city=_text(row.get("City")),
        state=_text(row.get("State")),
        country=_text(row.get("CountryName")),
        inspection_end_date=_text(row.get("InspectionEndDate")),
        fiscal_year=int(year) if year and year.isdigit() else None,
        program_area=_text(row.get("ProgramArea")),
        citation_id=_text(row.get("CitationID")) or "",
        reference=reference,
        section=citations[0].section_key if citations else None,
        short_description=_text(row.get("ShortDescription")) or "",
        long_description=_text(row.get("LongDescription")) or "",
    )


def fetch_citations(
    client: PoliteClient,
    credentials: Credentials,
    filters: Mapping[str, list[Any]],
    rows: int = MAX_ROWS,
    max_pages: int = 50,
    url: str = CITATIONS_URL,
    refresh: bool = False,
) -> CitationPull:
    """Every citation matching `filters`, page by page, with FDA's total to check against."""
    found: list[Citation] = []
    total = None
    times: list[str] = []
    for page in range(max_pages):
        body = citations_request(filters, start=1 + page * rows, rows=rows, with_total=page == 0)
        response = client.post_json(
            url, body, credentials.headers(), check=check_reply, refresh=refresh
        )
        citations, count = parse_citations(json.loads(response.text()))
        total = count if page == 0 else total
        times.append(response.fetched_at)
        found.extend(citations)
        if len(citations) < rows or (total is not None and len(found) >= total):
            break
    return CitationPull(found, total, min(times) if times else None)


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None
