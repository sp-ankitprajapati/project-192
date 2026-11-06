import json

from conftest import FIXTURES

from p192.atlas.letters import (
    FDA_BASE,
    column_map,
    find_act_sections,
    listing_hints,
    parse_datatables_json,
    parse_letter_html,
    parse_letter_text,
    parse_listing_html,
)

SYNTHETIC = FIXTURES / "synthetic"
LETTER_URL = (
    "https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations"
    "/warning-letters/example-pharma-private-limited-999999-10012026"
)


def test_column_map_finds_fields_by_header_name():
    headers = ["Posted Date", "Letter Issue Date", "Company Name", "Issuing Office", "Subject"]
    assert column_map(headers) == {
        "posted_date": 0,
        "letter_issue_date": 1,
        "company": 2,
        "issuing_office": 3,
        "subject": 4,
    }


def test_listing_html_rows_become_letter_refs():
    headers, refs = parse_listing_html((SYNTHETIC / "listing.html").read_text())

    assert len(headers) == 8
    assert len(refs) == 2  # the row without a link is skipped
    drug, device = refs
    assert drug.url == LETTER_URL
    assert drug.company == "Example Pharma Private Limited"
    assert drug.letter_issue_date == "2026-10-01"
    assert drug.posted_date == "2026-10-14"
    assert drug.is_drug_cgmp
    assert device.letter_issue_date == "2026-09-22"  # parsed from MM/DD/YYYY text
    assert not device.is_drug_cgmp


def test_datatables_json_rows_use_the_html_headers():
    headers, _ = parse_listing_html((SYNTHETIC / "listing.html").read_text())
    payload = json.loads((SYNTHETIC / "datatables.json").read_text())

    refs = parse_datatables_json(payload, headers, FDA_BASE)

    assert [r.company for r in refs] == ["Example Pharma Private Limited", "Demo API Company"]
    assert refs[1].url.startswith("https://www.fda.gov/")
    assert refs[1].subject == "CGMP/Active Pharmaceutical Ingredient (API)/Adulterated"
    assert all(r.is_drug_cgmp for r in refs)


def test_letter_facts_from_synthetic_letter():
    facts = parse_letter_html(LETTER_URL, (SYNTHETIC / "letter.html").read_text())

    assert facts.marcs_cms == "999999"  # the decoy number inside <script> is ignored
    assert facts.fei_numbers == ("9999999999",)
    assert facts.country == "India"  # "China" later in the body does not count
    assert facts.indian_state == "Telangana"
    assert facts.cfr_sections == ("211.192", "211.22", "211.165", "211.68", "211.84")
    assert facts.cfr_citations == (
        "211.192",
        "211.22(d)",
        "211.165(a)",
        "211.68(b)",
        "211.84(d)(1)",
    )
    assert facts.ich_references == ("Q9(R1)", "Q10")


def test_country_without_salutation_uses_start_of_text():
    facts = parse_letter_text("u", "Acme Ltd, Shanghai, China. Findings: 21 CFR 211.192.")
    assert facts.country == "China"
    assert facts.indian_state is None


def test_listing_hints_point_at_export_links():
    hints = listing_hints((SYNTHETIC / "listing.html").read_text())
    assert any(h.startswith("[.csv]") and "example-export.csv" in h for h in hints)


RECIPIENT = """Recipient:

Recipient Name
Mr. A. Kumar
Example Pharma Limited
Example House, Andheri (E)
Mumbai 400069
Maharashtra
India

Issuing Office:

Center for Drug Evaluation and Research (CDER)
United States
"""


def test_site_address_wins_over_the_recipient_block():
    body = (
        "The FDA inspected your drug manufacturing facility, Example Pharma Limited, "
        "FEI 3000000001, at Survey No. 5, Village Saily, Silvassa,\nDadra and Nagar Haveli and "
        "Daman and Diu, from January 5 to 9, 2026.\n\nThis warning letter summarizes..."
    )
    facts = parse_letter_text("u", RECIPIENT + "\n" + body)

    assert facts.site_fei == "3000000001"
    # the line break inside the sentence is kept out; the merged territory's full name wins
    assert facts.site_address == (
        "Survey No. 5, Village Saily, Silvassa, Dadra and Nagar Haveli and Daman and Diu"
    )
    assert (facts.country, facts.indian_state) == (
        "India",
        "Dadra and Nagar Haveli and Daman and Diu",
    )
    assert facts.place_source == "site address"


def test_bare_fei_number_and_city_only_address():
    body = (
        "FDA inspected your drug manufacturing facility, Example Pharma India Pvt. Ltd., "
        "3000000002, at Village Vasana, Taluka Sanand, Ahmedabad, India, from May 1 to 5, 2026."
    )
    facts = parse_letter_text("u", RECIPIENT + "\n" + body)

    assert facts.site_fei == "3000000002"
    assert (facts.country, facts.indian_state) == ("India", "Gujarat")  # from the city


def test_no_site_address_falls_back_to_the_recipient_block():
    body = "FDA reviewed records for your facility, Example Pharma Limited, FEI 3000000003. This..."
    facts = parse_letter_text("u", RECIPIENT + "\n" + body)

    assert (facts.site_fei, facts.site_address) == ("3000000003", None)
    assert (facts.country, facts.indian_state) == ("India", "Maharashtra")
    assert facts.place_source == "recipient address"


def test_act_sections_in_lists_and_with_letters():
    text = (
        "adulterated within the meaning of section 501(a)(2)(B) of the FD&C Act; see sections "
        "502(a) and 505(a), and section 505G(a)(1). Not the CFR: section 211.192."
    )
    assert find_act_sections(text) == ["501(a)(2)(B)", "502(a)", "505(a)", "505G(a)(1)"]
