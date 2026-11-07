"""Plant briefs from atlas files. The atlas is built with the atlas's own code from synthetic
plants (FEIs 3000000001 to 3000000003 are made up)."""

import json
from dataclasses import replace
from datetime import date

import pytest

from p192.atlas.__main__ import main
from p192.atlas.brief import (
    DISCLAIMER,
    FORM483_FAQ,
    BriefError,
    atlas_counts,
    brief_html,
    pick_excerpts,
    render_brief,
)
from p192.atlas.dashboard import Citation
from p192.atlas.letters import LetterFacts, LetterRef
from p192.atlas.precedents import Precedent
from p192.atlas.sites import build_site_profiles
from p192.common.jsonl import write_jsonl
from p192.redpen.form483 import load_form483
from p192.redpen.history import load_history
from p192.redpen.precedents import PrecedentScope, PrecedentSet, load_precedents

LETTER = "https://www.fda.gov/warning-letters/example-pharma-private-limited-999999-05022024"
SCOPE = "Form 483 citations from FDA's Data Dashboard, Drugs program area (synthetic)"
CAVEAT = "Not all inspections and their associated citations are included in the database."
PREPARED = date(2026, 11, 7)


def _citation(
    inspection, fei, cite_id, reference, short, end, firm="Example Pharma", city="Hyderabad"
):
    section = reference.split()[-1].split("(")[0]
    return Citation(inspection, fei, firm, city, None, "India", end, 2025, "Drugs",
                    cite_id, reference, section, short, "long")  # fmt: skip


@pytest.fixture
def atlas(tmp_path):
    ref = LetterRef(LETTER, "Example Pharma Private Limited", "2024-05-02", "2024-05-02",
                    "Center for Drug Evaluation and Research (CDER)",
                    "CGMP/Finished Pharmaceuticals/Adulterated")  # fmt: skip
    facts = LetterFacts(
        url=LETTER, marcs_cms="999999", fei_numbers=("3000000001",), country="India",
        indian_state="Telangana", cfr_sections=("211.192", "211.22"),
        cfr_citations=("211.192", "211.22(d)"), ich_references=(), text_chars=1000,
        site_fei="3000000001", violation_sections=("211.192", "211.22"),
    )  # fmt: skip
    citations = [
        _citation("9001", "3000000001", "2027", "21 CFR 211.192",
                  "Investigations of discrepancies, failures", "2025-03-14"),
        _citation("9001", "3000000001", "1105", "21 CFR 211.22(d)",
                  "Procedures not in writing, fully followed", "2025-03-14"),
        _citation("8001", "3000000001", "2028", "21 CFR 211.192",
                  "Extent of discrepancy, failure investigations", "2023-05-02"),
        _citation("7001", "3000000002", "3603", "21 CFR 211.160(b)",
                  "Scientifically sound laboratory controls", "2024-01-01",
                  firm="Other & Co <Labs>", city="Paithan"),
        _citation("6001", "3000000003", "2027", "21 CFR 211.192",
                  "Investigations of discrepancies, failures", "2022-02-02", firm="Third Pharma"),
    ]  # fmt: skip
    write_jsonl(tmp_path / "sites.jsonl", build_site_profiles([ref], [facts], citations))
    write_jsonl(tmp_path / "form483_citations.jsonl", citations)
    meta = {
        "scope": SCOPE,
        "caveat": CAVEAT,
        "caveat_source": "https://example.org/caveat",
        "filters": {"CountryName": ["India"]},
        "program_area": "Drugs",
    }
    (tmp_path / "form483_citations.meta.json").write_text(json.dumps(meta))
    return tmp_path


def test_counts_cover_every_plant_in_the_atlas(atlas):
    counts = atlas_counts(atlas)

    assert (counts.country, counts.inspections, counts.plants) == ("India", 4, 3)
    assert counts.by_section == {"211.192": 3, "211.22": 1, "211.160": 1}
    assert (counts.first_end, counts.last_end) == ("2022-02-02", "2025-03-14")
    assert (counts.letters, counts.letters_citing["211.192"]) == (1, 1)
    assert counts.ahead_of("211.22") == [("211.192", 3)]


def test_the_latest_483_comes_first_with_investigations_on_top(atlas):
    page = brief_html(atlas, "3000000001", PREPARED)

    assert "<h1>Example Pharma Private Limited</h1>" in page
    assert "FEI 3000000001 · Hyderabad, Telangana" in page
    assert "FDA public record · prepared 7 Nov 2026" in page
    assert "Form 483 from the inspection that ended 14 Mar 2025" in page
    assert (  # each row with how many inspections in the atlas cite the same section
        '<tr class="inv"><td>2027</td><td>21 CFR 211.192</td>'
        '<td>Investigations of discrepancies, failures</td><td class="num">3 of 4</td></tr>'
        "<tr><td>1105</td><td>21 CFR 211.22(d)</td>"
        '<td>Procedures not in writing, fully followed</td><td class="num">1 of 4</td></tr>'
    ) in page
    assert (
        '<p class="earlier"><b>Earlier Form 483s.</b> Inspection ended 2 May 2023: 1 citation, '
        "21 CFR <b>211.192 (cite 2028)</b>.</p>"
    ) in page


def test_figures_and_the_plants_own_warning_letter(atlas):
    page = brief_html(atlas, "3000000001", PREPARED)

    assert "<b>2</b><span>inspections with a Form 483</span>" in page
    assert (
        "<b>2 of 2</b><span>Form 483s citing investigations</span>"
        "<small>21 CFR 211.192; latest 14 Mar 2025</small>"
    ) in page
    assert "<b>1</b><span>FDA warning letter since May 2024</span><small>latest 2 May 2024" in page
    assert f'<a href="{LETTER}">2 May 2024</a>: violations cite 21 CFR 211.192, 211.22' in page


def test_context_sets_the_plant_beside_fda_and_the_atlas(atlas):
    page = brief_html(atlas, "3000000001", PREPARED)

    baseline = load_form483()
    for cite in ("2027", "2028"):  # the plant's 211.192 cites, newest inspection first
        o = next(o for o in baseline.observations if o.cite_id == cite)
        assert f"cite {cite} “{o.short_description}”" in page
        assert f"{o.frequency} times across {baseline.source['form_483s_issued']} 483s." in page
    assert page.index("cite 2027 “") < page.index("cite 2028 “")
    assert (
        "In India, 3 of the 4 drug inspections with a Form 483 in FDA's Data Dashboard "
        "(Feb 2022 to Mar 2025) cited 21 CFR 211.192, more than any other section."
    ) in page
    assert (
        "1 of the 1 FDA drug CGMP warning letter to plants in India, May 2024, cite 21 CFR 211.192"
    ) in page


def test_second_place_names_the_section_ahead(atlas):
    counts = replace(atlas_counts(atlas), by_section={"211.22": 5, "211.192": 3, "211.67": 1})
    page = render_brief(
        load_history(atlas, "3000000001"), counts, load_form483(), load_precedents(), PREPARED
    )

    assert "cited 21 CFR 211.192, second only to 21 CFR 211.22 (5)." in page


def test_quotes_come_from_other_plants_and_never_twice_from_one_letter(atlas):
    def precedent(check, fei, url, day, excerpt):
        return Precedent(check, "211.192", f"Company {fei}", fei, "1", day, url, 1, excerpt)

    found = PrecedentSet(
        PrecedentScope("synthetic letters", "211.192", 4, 4,
                       {"RP001": "root cause", "RP002": "other batches", "RP006": "OOS"}),
        (
            precedent("RP001", "3000000009", "https://x/a", "2025-01-01", "No root cause."),
            precedent("RP006", "3000000009", "https://x/a", "2025-01-01", "Retested, same letter."),
            precedent("RP006", "3000000007", "https://x/c", "2023-01-01", "Retested elsewhere."),
            precedent("RP002", "3000000001", LETTER, "2026-02-02", "This plant's own letter."),
            precedent("RP002", "3000000008", "https://x/b", "2026-01-01", "Did not extend."),
        ),
    )  # fmt: skip
    history = load_history(atlas, "3000000001")

    # cite 2027 on the latest 483 points to RP001 and RP006; cite 2028 on the earlier one, RP002
    assert [p.excerpt for p in pick_excerpts(history, found)] == [
        "No root cause.",
        "Retested elsewhere.",
    ]
    assert [p.excerpt for p in pick_excerpts(history, found, limit=3)][-1] == "Did not extend."


def test_a_plant_without_investigation_cites_still_gets_the_context(atlas):
    page = brief_html(atlas, "3000000002", PREPARED)

    assert "<h1>Other &amp; Co &lt;Labs&gt;</h1>" in page and "<Labs>" not in page
    assert "FEI 3000000002 · Paithan</div>" in page
    assert "<b>0 of 1</b>" in page
    assert "cited 21 CFR 211.192, more than any other section." in page
    assert page.count('<div class="quote">') == 2  # quotes on the general checks instead


def test_sources_quote_fda_and_say_who_made_the_page(atlas):
    page = brief_html(atlas, "3000000001", PREPARED)

    assert f"<li>{SCOPE}. FDA: “{CAVEAT}”" in page
    assert "“does not constitute a final Agency determination”" in page and FORM483_FAQ in page
    assert load_form483().source["file"] in page
    assert load_precedents().scope.scope in page
    assert DISCLAIMER in page


def test_no_brief_for_a_plant_the_atlas_does_not_hold(atlas, tmp_path):
    with pytest.raises(BriefError, match="holds nothing for FEI 3999999999"):
        brief_html(atlas, "3999999999", PREPARED)
    with pytest.raises(BriefError, match="neither"):
        brief_html(tmp_path / "missing", "3000000001", PREPARED)


def test_command_line_writes_one_page_per_plant(atlas, tmp_path, make_client, capsys):
    client, _ = make_client()
    out = tmp_path / "briefs"
    args = ["brief", "--fei", "3000000001", "3000000002", "--atlas", str(atlas)]

    assert main([*args, "--out-dir", str(out), "--date", "2026-11-07"], client) == 0
    assert sorted(p.name for p in out.iterdir()) == [
        "brief-3000000001.html",
        "brief-3000000002.html",
    ]
    assert "prepared 7 Nov 2026" in (out / "brief-3000000001.html").read_text("utf-8")

    unknown = ["brief", "--fei", "3999999999", "--atlas", str(atlas), "--out-dir", str(out)]
    assert main(unknown, client) == 1
    assert "cannot write the brief" in capsys.readouterr().err
