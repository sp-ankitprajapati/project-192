"""Inspection atlas command line. FDA's site needs open internet: run it in the Codespace, or
push a branch named atlas/run-<n> to run it on GitHub Actions (see .github/atlas-run-commands.txt).

uv run python -m p192.atlas probe          # fetch the listing once, report its structure
uv run python -m p192.atlas list --search India  # listing rows -> data/processed/*.jsonl
uv run python -m p192.atlas fetch          # drug CGMP letter pages -> facts per letter
uv run python -m p192.atlas summary        # rules cited in violations, overall and India
uv run python -m p192.atlas sites --country India  # one profile per facility (FEI)
uv run python -m p192.atlas citations --country India --since 2021-01-01  # 483s, needs a key
uv run python -m p192.atlas save-fixtures  # copy a few cached letters into tests
uv run python -m p192.atlas precedents --section 211.192 --country India --pages DIR --scope TEXT
                                           # red pen precedents from saved pages, offline
uv run python -m p192.atlas download URL --to FILE  # one polite, cached download
uv run python -m p192.atlas brief --fei 3012932394 --atlas DIR  # one-page plant brief, offline
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from collections import Counter
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

from p192.atlas.brief import BriefError, atlas_counts, brief_html
from p192.atlas.dashboard import (
    API_DOCS,
    CITATIONS_URL,
    KEY_ENV,
    USER_ENV,
    Citation,
    CitationPull,
    DashboardError,
    credentials_from_env,
    fetch_citations,
)
from p192.atlas.letters import (
    FDA_BASE,
    LISTING_URL,
    LetterRef,
    datatables_page_url,
    datatables_source,
    listing_hints,
    parse_datatables_json,
    parse_letter_html,
    parse_listing_html,
)
from p192.atlas.observations import (
    OBSERVATIONS_PAGE,
    ObservationFormatError,
    ObservationYear,
    parse_observation_year,
)
from p192.atlas.precedents import find_precedents, precedent_metadata
from p192.atlas.sites import build_site_profiles, facts_from_row, ref_from_row
from p192.common.html import html_to_text
from p192.common.http import (
    DEFAULT_CACHE_DIR,
    BlockedError,
    FetchError,
    PoliteClient,
    RobotsDisallowedError,
)
from p192.common.jsonl import read_jsonl, write_jsonl
from p192.common.xlsx import XlsxError, read_xlsx

REFS_PATH = Path("data/processed/warning_letters.jsonl")
FACTS_PATH = Path("data/processed/warning_letter_facts.jsonl")
SITES_PATH = Path("data/processed/sites.jsonl")
CITATIONS_PATH = Path("data/processed/form483_citations.jsonl")
PRECEDENTS_PATH = Path("src/p192/redpen/precedents.jsonl")
PROBE_DIR = Path("data/raw/probe")
FIXTURE_DIR = Path("tests/fixtures/fda")
BRIEFS_DIR = Path("data/processed/briefs")


def cmd_probe(args: argparse.Namespace, client: PoliteClient) -> int:
    response = client.get(args.listing_url)
    probe_dir = Path(args.probe_dir)
    probe_dir.mkdir(parents=True, exist_ok=True)
    saved = probe_dir / "warning-letters.html"
    saved.write_bytes(response.body)
    html = response.text()
    headers, refs = parse_listing_html(html, base_url=args.listing_url)
    source = "cache" if response.from_cache else "network"
    print(f"listing: {args.listing_url}")
    print(f"  saved {len(response.body):,} bytes to {saved} (from {source})")
    print(f"  table headers: {headers}")
    print(f"  rows with letter links: {len(refs)}")
    for ref in refs[:3]:
        print(f"    {ref.letter_issue_date} | {ref.company} | {ref.subject} | {ref.url}")
    hints = listing_hints(html)
    print(f"  data-loading hints: {len(hints)}")
    for hint in hints[:12]:
        print("    " + hint[:220])
    return 0


def cmd_list(args: argparse.Namespace, client: PoliteClient) -> int:
    html = client.get(args.listing_url, refresh=args.refresh).text()
    headers, refs = parse_listing_html(html, args.listing_url)
    source = None if args.first_page_only else datatables_source(html, args.listing_url)
    if source is None:
        if args.search:
            print("the listing page offers no search endpoint; cannot --search", file=sys.stderr)
            return 1
        print(f"reading the listing page's own table only ({len(refs)} rows)")
    elif not headers:
        print("no table headers on the listing page; cannot map JSON columns", file=sys.stderr)
        return 1
    else:
        refs = []
        for page in range(args.max_pages):
            url = datatables_page_url(source, page * args.page_size, args.page_size, args.search)
            payload = json.loads(client.get(url, refresh=args.refresh).text())
            refs.extend(parse_datatables_json(payload, headers, args.listing_url))
            total = payload.get("recordsFiltered")
            if page == 0:
                scope = f" for {args.search!r}" if args.search else ""
                print(f"FDA reports {total} matching letters{scope}")
            seen = (page + 1) * args.page_size
            if not payload.get("data") or (isinstance(total, int) and seen >= total):
                break
        else:
            print(f"stopped after --max-pages {args.max_pages}; the list may be incomplete")
    unique = list({ref.url: ref for ref in refs}.values())
    written = write_jsonl(Path(args.out), unique)
    drug_cgmp = sum(ref.is_drug_cgmp for ref in unique)
    print(f"wrote {written} letters ({drug_cgmp} drug CGMP) to {args.out}")
    return 0 if written else 1


class MissingInputError(Exception):
    """An earlier step's output file is not there yet."""


def _rows(path_arg: str, made_by: str) -> list[dict[str, Any]]:
    path = Path(path_arg)
    if not path.exists():
        raise MissingInputError(f"{path} does not exist yet; run `{made_by}` first")
    return list(read_jsonl(path))


def cmd_fetch(args: argparse.Namespace, client: PoliteClient) -> int:
    refs = [LetterRef(**row) for row in _rows(args.refs, "list")]
    if not args.all_subjects:
        refs = [ref for ref in refs if ref.is_drug_cgmp]
    refs = refs[: args.limit]
    facts = []
    from_cache = 0
    for i, ref in enumerate(refs, 1):
        try:
            response = client.get(ref.url)
        except BlockedError:
            raise
        except (FetchError, RobotsDisallowedError) as err:
            print(f"[{i}/{len(refs)}] skipped: {err}", file=sys.stderr)
            continue
        from_cache += response.from_cache
        fact = parse_letter_html(ref.url, response.text())
        facts.append(fact)
        sections = ", ".join(fact.cfr_sections[:5]) or "no CFR sections found"
        print(f"[{i}/{len(refs)}] {ref.company[:45]} | {fact.country} | {sections}")
    write_jsonl(Path(args.out), facts)
    fetched = len(facts) - from_cache
    print(
        f"wrote {len(facts)} letters to {args.out} ({fetched} downloaded, {from_cache} from cache)"
    )
    return 0 if facts else 1


def _top(counter: Counter[str], n: int) -> str:
    return ", ".join(f"{key} ({count})" for key, count in counter.most_common(n)) or "none"


def cmd_summary(args: argparse.Namespace, client: PoliteClient) -> int:
    rows = _rows(args.facts, "fetch")
    india = [row for row in rows if row["country"] == "India"]
    print(f"letters: {len(rows)} (India: {len(india)})")
    print("countries: " + _top(Counter(row["country"] or "unknown" for row in rows), 10))
    for label, subset in (("all letters", rows), ("India", india)):
        counts = Counter(s for row in subset for s in row.get("violation_sections", []))
        print(f"CFR sections in violation headings, {label} (letters): {_top(counts, args.top)}")
    act = Counter(section for row in rows for section in row.get("act_sections", []))
    print("FD&C Act sections (letters citing each): " + _top(act, args.top))
    ich = Counter(code for row in rows for code in row["ich_references"])
    print("ICH references (letters citing each): " + _top(ich, args.top))
    return 0


def page_name(url: str) -> str:
    """The file name `save-fixtures` gives a letter's page: its URL's last part, plus .html."""
    slug = urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or "letter"
    return f"{slug}.html"


def cmd_save_fixtures(args: argparse.Namespace, client: PoliteClient) -> int:
    fixture_dir = Path(args.fixture_dir)
    fixture_dir.mkdir(parents=True, exist_ok=True)
    index = []
    rows = _rows(args.facts, "fetch")
    if args.country:
        rows = [row for row in rows if row["country"] == args.country]
    for row in rows[: args.count]:
        cached = client.cached(row["url"])
        if cached is None:
            print(f"not in cache, skipped: {row['url']}", file=sys.stderr)
            continue
        name = page_name(row["url"])
        (fixture_dir / name).write_bytes(cached.body)
        index.append({"file": name, "url": row["url"], "fetched_at": cached.fetched_at, **row})
    (fixture_dir / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print(f"saved {len(index)} letters to {fixture_dir}; review index.json before committing")
    return 0 if index else 1


def cmd_sites(args: argparse.Namespace, client: PoliteClient) -> int:
    refs = [ref_from_row(row) for row in _rows(args.refs, "list")]
    facts = [facts_from_row(row) for row in _rows(args.facts, "fetch")]
    citations = (
        [Citation(**row) for row in _rows(args.citations, "citations")] if args.citations else []
    )
    profiles = build_site_profiles(refs, facts, citations)
    if args.country:
        profiles = [p for p in profiles if p.country == args.country]
    written = write_jsonl(Path(args.out), profiles)
    letters = sum(len(p.letters) for p in profiles)
    inspections = sum(len(p.form483_inspections) for p in profiles)
    scope = f" in {args.country}" if args.country else ""
    with_483 = f", {inspections} inspections with a Form 483" if citations else ""
    print(f"{written} sites{scope}, {letters} letters{with_483}; profiles in {args.out}")
    for p in profiles:
        place = p.indian_state or p.city or p.country or "country unknown"
        print(f"  {p.last_activity} | {p.companies[0][:42]} | {place} | {p.key}")
        if p.letters:
            cfr = ", ".join(list(p.cfr_section_counts)[:5])
            act = ", ".join(list(p.act_section_counts)[:2])
            cites = "; ".join(x for x in (cfr and f"21 CFR {cfr}", act and f"FD&C Act {act}") if x)
            noun = "letter" if len(p.letters) == 1 else "letters"
            print(f"      {len(p.letters)} {noun}; violations cite {cites or 'nothing recognised'}")
        if p.form483_inspections:
            top = ", ".join(f"{s} ({n})" for s, n in list(p.form483_section_counts.items())[:5])
            noun = "inspection" if len(p.form483_inspections) == 1 else "inspections"
            print(
                f"      {len(p.form483_inspections)} {noun} with a 483, latest "
                f"{p.last_inspection_date}; 21 CFR cited: {top or 'none recognised'}"
            )
    return 0 if written else 1


def cmd_citations(args: argparse.Namespace, client: PoliteClient) -> int:
    """Form 483 citations from FDA's Data Dashboard API; needs the owner's credentials."""
    credentials = credentials_from_env()
    if credentials is None:
        print(
            f"FDA Data Dashboard credentials are not set: put the registered email in {USER_ENV} "
            f"and the key in {KEY_ENV} (docs/status.md, open items)",
            file=sys.stderr,
        )
        return 4
    filters: dict[str, list[Any]] = {}
    if args.country:
        filters["CountryName"] = [args.country]
    if args.fei:
        filters["FEINumber"] = [int(fei) for fei in args.fei]
    if args.since:
        filters["InspectionEndDateFrom"] = [args.since]
    if args.until:
        filters["InspectionEndDateTo"] = [args.until]
    if not filters:
        print("give at least one of --country, --fei, --since, --until", file=sys.stderr)
        return 1
    try:
        pull = fetch_citations(client, credentials, filters, url=args.api_url, refresh=args.refresh)
    except DashboardError as err:
        # run logs are committed, so never echo the registered email or key, even from FDA
        message = str(err).replace(credentials.key, "<key>").replace(credentials.user, "<user>")
        print(f"FDA's Data Dashboard refused the request: {message}", file=sys.stderr)
        return 1
    citations, total = pull.citations, pull.total
    print(f"FDA reports {total if total is not None else 'no total for'} matching citations")
    if args.program_area:
        wanted = args.program_area.lower()
        citations = [c for c in citations if (c.program_area or "").lower() == wanted]
        print(f"kept {len(citations)} in program area {args.program_area!r}")
    written = write_jsonl(Path(args.out), citations)
    dates = sorted(d for c in citations if (d := c.inspection_end_date))
    span = f", inspections ending {dates[0]} to {dates[-1]}" if dates else ""
    inspections = len({c.inspection_id for c in citations})
    plants = len({c.fei for c in citations})
    print(f"wrote {written} citations from {inspections} inspections at {plants} plants{span}")
    meta = citations_metadata(args, filters, pull, citations, dates)
    meta_path = Path(args.out).with_suffix(".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"scope: {meta['scope']} ({meta_path})")
    by_inspection: dict[str, set[str]] = {}
    for c in citations:
        if c.section:
            by_inspection.setdefault(c.inspection_id, set()).add(c.section)
    sections = Counter(section for own in by_inspection.values() for section in own)
    print("21 CFR sections cited (inspections citing each): " + _top(sections, args.top))
    return 0


# FDA's words on its Inspection Citation page (read 2026-11-06)
CITATIONS_CAVEAT = (
    "Not all inspections and their associated citations are included in the database."
)
CITATIONS_CAVEAT_SOURCE = (
    "https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/"
    "inspection-references/inspection-citation"
)


def citations_metadata(
    args: argparse.Namespace,
    filters: dict[str, list[Any]],
    pull: CitationPull,
    kept: list[Citation],
    dates: list[str],
) -> dict[str, Any]:
    """Where a citations file came from, stored once beside it; red pen prints its scope."""
    area = f", {args.program_area} program area" if args.program_area else ""
    where = f" in {args.country}" if args.country else ""
    span = f" ending {dates[0]} to {dates[-1]}" if dates else ""
    day = (pull.fetched_at or "")[:10]
    return {
        "scope": (
            f"Form 483 citations from FDA's Data Dashboard{area}, inspections{where}{span}, "
            f"retrieved {day or 'at an unrecorded time'}"
        ),
        "source": "FDA Data Dashboard API, inspections_citations",
        "documentation": API_DOCS,
        "filters": filters,
        "program_area": args.program_area,
        "retrieved_at": pull.fetched_at,
        "fda_total": pull.total,
        "citations": len(kept),
        "inspections": len({c.inspection_id for c in kept}),
        "plants": len({c.fei for c in kept}),
        "caveat": CITATIONS_CAVEAT,
        "caveat_source": CITATIONS_CAVEAT_SOURCE,
    }


def cmd_precedents(args: argparse.Namespace, client: PoliteClient) -> int:
    """Reads listing rows and saved letter pages only; never uses the network client."""
    refs = [ref for ref in map(ref_from_row, _rows(args.refs, "list")) if ref.is_drug_cgmp]
    pages = Path(args.pages)
    missing = [ref for ref in refs if not (pages / page_name(ref.url)).is_file()]
    if missing:
        print(
            f"{len(missing)} of {len(refs)} drug CGMP letters in {args.refs} have no saved page "
            f"in {pages}, e.g. {page_name(missing[0].url)}; counts would be wrong without them",
            file=sys.stderr,
        )
        return 1
    letters = [
        (ref, html_to_text((pages / page_name(ref.url)).read_text(encoding="utf-8")))
        for ref in refs
    ]
    run = find_precedents(letters, section=args.section, country=args.country)
    out = Path(args.out)
    written = write_jsonl(out, run.precedents)
    meta_path = out.with_suffix(".meta.json")
    meta = precedent_metadata(run, args.scope, args.section, args.country)
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    sources = ", ".join(f"{source} {n}" for source, n in run.country_sources.items())
    print(
        f"read {run.letters_read} letters; {run.letters_in_scope} about plants in {args.country} "
        f"(country from: {sources or 'none'}), {run.first_letter_date} to {run.last_letter_date}"
    )
    print(
        f"21 CFR {args.section}: cited in the violations of {run.letters_citing_section} letters, "
        f"heading a numbered violation in {run.letters_with_section_violation}; "
        f"{run.letters_without_numbered_violations} letters number no violations"
    )
    for check_id, label in meta["topics"].items():
        print(f"  {check_id} ({label}): {run.letters_by_check[check_id]} letters")
    print(f"wrote {written} precedents to {out} and their scope to {meta_path}")
    return 0 if run.letters_in_scope else 1


def cmd_observations(args: argparse.Namespace, client: PoliteClient) -> int:
    """Summarise one year of FDA's Inspection Observations file; reads a saved file only."""
    try:
        year = parse_observation_year(read_xlsx(args.file), args.fiscal_year, args.program)
    except (XlsxError, ObservationFormatError) as err:
        print(f"cannot read {args.file}: {err}", file=sys.stderr)
        return 1
    issued = f"{year.form_483s_issued:,}" if year.form_483s_issued else "an unstated number of"
    print(
        f"FY{year.fiscal_year} {year.program_area} (inspections ending {year.inspections_window}): "
        f"{len(year.observations)} observation types cited {year.times_cited:,} times on "
        f"{issued} Form 483s in FDA's system"
    )
    print("most cited:")
    for o in year.observations[: args.top]:
        name = f'{o.reference} "{o.short_description}"'
        print(f"  #{o.rank} cite {o.cite_id} {name}: {o.frequency}")
    if args.section:
        print(f"21 CFR {args.section}:")
        for o in year.for_section(args.section):
            print(f'  #{o.rank} cite {o.cite_id} "{o.short_description}": {o.frequency}')
    if args.redpen_out:
        if not (args.section and args.file_url):
            print("--redpen-out needs --section and --file-url", file=sys.stderr)
            return 1
        out = Path(args.redpen_out)
        out.write_text(
            json.dumps(form483_baseline(year, args.section, args.file_url), indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"wrote red pen's Form 483 baseline to {out}")
    return 0


def form483_baseline(year: ObservationYear, section: str, file_url: str) -> dict[str, Any]:
    """What red pen reads: one section's observations from one year's file, with its source."""
    return {
        "source": {
            "title": f"FDA Inspection Observations, FY{year.fiscal_year}",
            "page": OBSERVATIONS_PAGE,
            "file": file_url,
            "tab": year.program_area,
            "fiscal_year": year.fiscal_year,
            "inspections_window": year.inspections_window,
            "form_483s_issued": year.form_483s_issued,
            "observation_types": len(year.observations),
            "times_cited": year.times_cited,
        },
        "section": section,
        "observations": [asdict(o) for o in year.for_section(section)],
        "generated": (
            "Written by `python -m p192.atlas observations --redpen-out`; never edit by hand. "
            "How and when to regenerate: docs/decisions/0004-redpen-form483-baseline.md."
        ),
    }


def cmd_seed_cache(args: argparse.Namespace, client: PoliteClient) -> int:
    """Put letter pages saved by `save-fixtures` back into the HTTP cache (no network)."""
    pages = Path(args.pages)
    index_path = pages / "index.json"
    if not index_path.exists():
        print(f"nothing to seed: {index_path} does not exist", file=sys.stderr)
        return 1
    seeded = 0
    for entry in json.loads(index_path.read_text(encoding="utf-8")):
        page = pages / entry["file"]
        if not page.is_file() or client.cached(entry["url"]) is not None:
            continue
        content_type = "text/html; charset=utf-8"
        client.remember(entry["url"], page.read_bytes(), content_type, entry["fetched_at"])
        seeded += 1
    print(f"seeded the cache with {seeded} saved pages from {pages}")
    return 0


def cmd_download(args: argparse.Namespace, client: PoliteClient) -> int:
    url = urllib.parse.urljoin(FDA_BASE, args.url)
    response = client.get(url)
    out = Path(args.to)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(response.body)
    source = "cache" if response.from_cache else "network"
    kind = response.content_type or "unknown type"
    print(f"saved {len(response.body):,} bytes ({kind}) from {url} to {out} (from {source})")
    return 0


def cmd_brief(args: argparse.Namespace, client: PoliteClient) -> int:
    """One-page HTML brief per plant from atlas files (no network; decision 0008)."""
    atlas_dir = Path(args.atlas)
    prepared = args.date or date.today()
    try:
        counts = atlas_counts(atlas_dir)
        pages = {fei: brief_html(atlas_dir, fei, prepared, counts) for fei in args.fei}
    except BriefError as err:
        print(f"cannot write the brief: {err}", file=sys.stderr)
        return 1
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for fei, page in pages.items():
        path = out_dir / f"brief-{fei}.html"
        path.write_text(page, encoding="utf-8")
        print(f"wrote {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m p192.atlas",
        description="Inspection atlas: FDA warning letters, parsed and counted.",
    )
    parser.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between requests")
    sub = parser.add_subparsers(dest="command", required=True)

    probe = sub.add_parser("probe", help="fetch the listing page once and report its structure")
    probe.add_argument("--listing-url", default=LISTING_URL)
    probe.add_argument("--probe-dir", default=str(PROBE_DIR))
    probe.set_defaults(handler=cmd_probe)

    listing = sub.add_parser("list", help="save listing rows as JSON Lines")
    listing.add_argument("--listing-url", default=LISTING_URL)
    listing.add_argument("--search", help="FDA's full-text search, e.g. India (matches prefixes)")
    listing.add_argument(
        "--first-page-only", action="store_true", help="only the rows in the page's own HTML"
    )
    listing.add_argument(
        "--refresh", action="store_true", help="fetch the listing again to find new letters"
    )
    listing.add_argument("--page-size", type=int, default=100)
    listing.add_argument("--max-pages", type=int, default=50)
    listing.add_argument("--out", default=str(REFS_PATH))
    listing.set_defaults(handler=cmd_list)

    fetch = sub.add_parser("fetch", help="fetch letter pages and extract facts")
    fetch.add_argument("--refs", default=str(REFS_PATH))
    fetch.add_argument("--out", default=str(FACTS_PATH))
    fetch.add_argument("--limit", type=int, default=25)
    fetch.add_argument("--all-subjects", action="store_true", help="not only drug CGMP letters")
    fetch.set_defaults(handler=cmd_fetch)

    summary = sub.add_parser("summary", help="most-cited CFR sections, overall and for India")
    summary.add_argument("--facts", default=str(FACTS_PATH))
    summary.add_argument("--top", type=int, default=10)
    summary.set_defaults(handler=cmd_summary)

    fixtures = sub.add_parser("save-fixtures", help="copy cached letter pages into tests")
    fixtures.add_argument("--facts", default=str(FACTS_PATH))
    fixtures.add_argument("--count", type=int, default=3)
    fixtures.add_argument("--country", help="only letters to sites in this country, e.g. India")
    fixtures.add_argument("--fixture-dir", default=str(FIXTURE_DIR))
    fixtures.set_defaults(handler=cmd_save_fixtures)

    sites = sub.add_parser("sites", help="group letters by facility (FEI) into site profiles")
    sites.add_argument("--refs", default=str(REFS_PATH))
    sites.add_argument("--facts", default=str(FACTS_PATH))
    sites.add_argument("--country", help="only sites in this country, e.g. India")
    sites.add_argument("--citations", help="Form 483 citations from `citations` (JSON Lines)")
    sites.add_argument("--out", default=str(SITES_PATH))
    sites.set_defaults(handler=cmd_sites)

    precedents = sub.add_parser(
        "precedents", help="red pen precedents from saved letter pages (no network)"
    )
    precedents.add_argument("--section", required=True, help="21 CFR section, e.g. 211.192")
    precedents.add_argument("--country", required=True, help="where the plants are, e.g. India")
    precedents.add_argument("--refs", default=str(REFS_PATH), help="listing rows (JSON Lines)")
    precedents.add_argument(
        "--pages", required=True, help="saved letter pages, named as save-fixtures names them"
    )
    precedents.add_argument(
        "--scope", required=True, help="what the letters are, stored for red pen to print"
    )
    precedents.add_argument("--out", default=str(PRECEDENTS_PATH))
    precedents.set_defaults(handler=cmd_precedents)

    citations = sub.add_parser(
        "citations", help="Form 483 citations from FDA's Data Dashboard API (needs credentials)"
    )
    citations.add_argument("--country", help="FDA's CountryName, e.g. India")
    citations.add_argument("--fei", nargs="+", help="only these FEI numbers")
    citations.add_argument("--since", help="inspections ending on or after, YYYY-MM-DD")
    citations.add_argument("--until", help="inspections ending on or before, YYYY-MM-DD")
    citations.add_argument("--program-area", help="keep only this ProgramArea, e.g. Drugs")
    citations.add_argument("--top", type=int, default=10)
    citations.add_argument("--refresh", action="store_true", help="ask FDA again, not the cache")
    citations.add_argument("--api-url", default=CITATIONS_URL, help=argparse.SUPPRESS)
    citations.add_argument("--out", default=str(CITATIONS_PATH))
    citations.set_defaults(handler=cmd_citations)

    observations = sub.add_parser(
        "observations", help="summarise a saved FDA Inspection Observations file (no network)"
    )
    observations.add_argument("--file", required=True, help="the year's .xlsx, saved earlier")
    observations.add_argument("--fiscal-year", type=int, required=True)
    observations.add_argument("--program", default="Drugs", help="the tab to read")
    observations.add_argument("--section", help="21 CFR section to list, e.g. 211.192")
    observations.add_argument("--top", type=int, default=10)
    observations.add_argument("--file-url", help="where FDA publishes this file (for --redpen-out)")
    observations.add_argument("--redpen-out", help="write red pen's Form 483 baseline here")
    observations.set_defaults(handler=cmd_observations)

    seed = sub.add_parser("seed-cache", help="put pages saved by save-fixtures back in the cache")
    seed.add_argument("--pages", required=True, help="a folder written by save-fixtures")
    seed.set_defaults(handler=cmd_seed_cache)

    download = sub.add_parser("download", help="save one URL (or FDA path) to a file, politely")
    download.add_argument("url", help="full URL, or a path on www.fda.gov")
    download.add_argument("--to", required=True, help="file to write")
    download.set_defaults(handler=cmd_download)

    brief = sub.add_parser("brief", help="one-page HTML brief of a plant's FDA record (no network)")
    brief.add_argument("--fei", nargs="+", required=True, help="the plants' FEI numbers")
    brief.add_argument(
        "--atlas",
        default="data/processed",
        help="folder with sites.jsonl and form483_citations.jsonl (e.g. india/ on atlas-data)",
    )
    brief.add_argument("--out-dir", default=str(BRIEFS_DIR), help="writes brief-<FEI>.html here")
    brief.add_argument(
        "--date", type=date.fromisoformat, help="the date printed as prepared (default today)"
    )
    brief.set_defaults(handler=cmd_brief)
    return parser


def main(argv: list[str] | None = None, client: PoliteClient | None = None) -> int:
    args = build_parser().parse_args(argv)
    if client is None:
        client = PoliteClient(cache_dir=Path(args.cache_dir), min_interval_s=args.interval)
    try:
        return args.handler(args, client)
    except BlockedError as err:
        print(f"stopped by the site's bot protection, not retrying: {err}", file=sys.stderr)
        return 3
    except RobotsDisallowedError as err:
        print(f"stopped: {err}", file=sys.stderr)
        return 2
    except FetchError as err:
        print(f"fetch failed: {err}", file=sys.stderr)
        return 1
    except MissingInputError as err:
        print(f"nothing to read: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
