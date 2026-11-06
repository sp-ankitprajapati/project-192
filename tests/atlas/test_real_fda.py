"""Parsers against real public FDA pages, saved by the atlas-run workflow on 2026-11-06.

Expected values were checked by hand against the text of each page, not copied from parser output.
"""

import json
import urllib.parse

from conftest import FIXTURES

from p192.atlas.letters import (
    FDA_BASE,
    datatables_page_url,
    datatables_source,
    parse_datatables_json,
    parse_letter_html,
    parse_listing_html,
)

REAL = FIXTURES / "fda"
LETTERS = (
    f"{FDA_BASE}/inspections-compliance-enforcement-and-criminal-investigations/warning-letters"
)
BANGZE = "guangdong-bangze-medicine-co-ltd-734509-10262026"
JIUGONG = "guangzhou-jiugong-research-and-development-biotechnology-co-ltd-737769-10272026"


def _listing_html() -> str:
    return (REAL / "listing.html").read_text(encoding="utf-8")


def test_real_listing_page_headers_and_first_rows():
    headers, refs = parse_listing_html(_listing_html())

    assert headers == [
        "Posted Date",
        "Letter Issue Date",
        "Company Name",
        "Issuing Office",
        "Subject",
        "Response Letter",
        "Closeout Letter",
        "Excerpt",
    ]
    assert len(refs) == 10  # the page's HTML holds only the first 10 rows; the rest come as JSON
    first = refs[0]
    assert first.url == f"{LETTERS}/{BANGZE}"
    assert first.company == "Guangdong Bangze Medicine Co., Ltd."
    assert (first.letter_issue_date, first.posted_date) == ("2026-10-26", "2026-11-03")
    assert first.issuing_office == "Center for Drug Evaluation and Research (CDER)"
    assert first.is_drug_cgmp
    assert not refs[1].is_drug_cgmp  # New Green Nutrition: Unapproved New Drugs/Misbranded


def test_real_listing_page_reveals_its_json_endpoint():
    source = datatables_source(_listing_html(), FDA_BASE)

    assert source is not None
    assert source.ajax_url == "https://www.fda.gov/datatables/views/ajax"
    assert source.total == 3797
    assert len(source.sortable) == 8
    assert source.sortable[-1] is False  # the Excerpt column

    query = urllib.parse.parse_qs(urllib.parse.urlsplit(datatables_page_url(source, 100, 50)).query)
    assert (query["start"], query["length"]) == (["100"], ["50"])
    assert query["view_name"] == ["warning_letter_solr_index"]
    assert query["order[0][dir]"] == ["desc"]
    assert "search_api_fulltext" not in query


def test_real_json_page_for_india():
    headers, _ = parse_listing_html(_listing_html())
    payload = json.loads((REAL / "datatables-india.json").read_text(encoding="utf-8"))

    refs = parse_datatables_json(payload, headers, FDA_BASE)

    assert payload["recordsFiltered"] == 96
    assert len(refs) == 10
    assert refs[1].company == "Reliance Life Sciences Private Limited"
    assert refs[1].letter_issue_date == "2026-08-18"
    assert refs[1].url == f"{LETTERS}/reliance-life-sciences-private-limited-730801-08182026"
    # a bioequivalence letter to a doctor, not a CGMP letter to a site
    not_cgmp = [ref.company for ref in refs if not ref.is_drug_cgmp]
    assert not_cgmp == ["Pratik Doshi, M.D. / Alembic Pharmaceuticals Ltd."]


def test_real_letter_bangze():
    url = f"{LETTERS}/{BANGZE}"
    facts = parse_letter_html(url, (REAL / f"{BANGZE}.html").read_text(encoding="utf-8"))

    assert facts.marcs_cms == "734509"
    assert facts.fei_numbers == ("3035364398",)
    assert facts.country == "China"
    assert facts.indian_state is None
    # "21 CFR, parts 210 and 211" is a reference to the whole rule book, not a citation
    assert facts.cfr_citations == (
        "211.84(d)(1)",
        "211.84(d)(2)",
        "211.165(a)",
        "211.165(b)",
        "211.22",
        "211.166(a)",
        "211.100(a)",
        "211.34",
    )
    assert facts.ich_references == ()


def test_real_letter_jiugong_cites_a_color_additive_rule():
    url = f"{LETTERS}/{JIUGONG}"
    facts = parse_letter_html(url, (REAL / f"{JIUGONG}.html").read_text(encoding="utf-8"))

    assert facts.marcs_cms == "737769"
    assert facts.fei_numbers == ("3043646847",)
    assert facts.country == "China"
    assert facts.cfr_citations == ("81.30(j)(1)", "211.22")  # FD&C Red No. 2, then the QU
