"""Red pen with a plant's own FDA history. The atlas folder is built with the atlas's own code
from synthetic plants (FEIs 3000000001 and 3000000002 are made up)."""

import json

import pytest
from conftest import FIXTURES

from p192.atlas.dashboard import Citation
from p192.atlas.letters import LetterFacts, LetterRef
from p192.atlas.sites import build_site_profiles
from p192.common.jsonl import write_jsonl
from p192.redpen.__main__ import format_text, main
from p192.redpen.checks import review
from p192.redpen.history import HistoryError, load_history
from p192.redpen.report import load_report

WEAK = FIXTURES / "synthetic" / "investigations" / "weak_human_error.md"
LETTER = "https://www.fda.gov/warning-letters/example-pharma-private-limited-999999-05022024"
SCOPE = "Form 483 citations from FDA's Data Dashboard, Drugs program area (synthetic)"


def _citation(inspection, fei, cite_id, reference, short, date, firm="Example Pharma"):
    section = reference.split()[-1].split("(")[0]
    return Citation(inspection, fei, firm, "Hyderabad", None, "India", date, 2025, "Drugs",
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
                  "Scientifically sound laboratory controls", "2024-01-01", firm="Other Labs"),
    ]  # fmt: skip
    write_jsonl(tmp_path / "sites.jsonl", build_site_profiles([ref], [facts], citations))
    write_jsonl(tmp_path / "form483_citations.jsonl", citations)
    meta = {"scope": SCOPE, "caveat": "Not all inspections ...", "caveat_source": "https://x"}
    (tmp_path / "form483_citations.meta.json").write_text(json.dumps(meta))
    return tmp_path


def test_loads_one_plants_inspections_and_letters(atlas):
    history = load_history(atlas, "3000000001")

    assert history.found
    assert history.companies == ("Example Pharma Private Limited",)
    assert history.place == "Telangana"
    assert [i.inspection_id for i in history.inspections] == ["9001", "8001"]  # newest first
    assert [i.inspection_id for i in history.inspections_citing("2028")] == ["8001"]
    assert [letter.url for letter in history.letters_citing_section("211.192")] == [LETTER]
    assert history.citations_scope == SCOPE


def test_text_output_says_what_fda_already_cited_at_this_plant(atlas):
    report = load_report(WEAK)
    text = format_text(report, review(report), history=load_history(atlas, "3000000001"))

    assert (
        "Plant history for FEI 3000000001 (given with --fei): Example Pharma Private Limited, "
        "Telangana. 2 inspections with a Form 483 in the atlas (latest ending 2025-03-14); "
        "1 warning letter (latest 2024-05-02)."
    ) in text
    assert f"  Form 483 data: {SCOPE}." in text
    assert (  # RP001, human error: FDA's general investigation observation
        '  This plant (FEI 3000000001): FDA cited the same observation, cite 2027 "Investigations '
        'of discrepancies, failures" (21 CFR 211.192), on the 483s of 1 of its 2 inspections in '
        "the atlas; latest ending 2025-03-14 (inspection 9001)."
    ) in text
    assert "cite 2028" in text and "(inspection 8001)" in text  # RP002, other batches
    assert (
        "  This plant (FEI 3000000001): 21 CFR 211.192 heads a violation in 1 of its 1 warning "
        f"letter; latest 2024-05-02: {LETTER}"
    ) in text
    # RP004 and RP005 rest on ICH Q10 and get no plant lines: two flags, two letter lines
    assert text.count("This plant (FEI 3000000001): 21 CFR 211.192 heads a violation") == 2


def test_a_plant_whose_483s_never_cite_the_section(atlas):
    report = load_report(WEAK)
    text = format_text(report, review(report), history=load_history(atlas, "3000000002"))

    assert (
        "  This plant (FEI 3000000002): none of its 1 inspection in the atlas has a 483 citing "
        "21 CFR 211.192."
    ) in text


def test_an_unknown_plant_is_not_called_clean(atlas):
    report = load_report(WEAK)
    text = format_text(report, review(report), history=load_history(atlas, "3999999999"))

    assert "Plant history for FEI 3999999999 (given with --fei): nothing in the atlas." in text
    assert "That is not a clean record." in text
    assert "This plant (FEI" not in text


def test_missing_metadata_says_the_scope_is_unknown(atlas):
    (atlas / "form483_citations.meta.json").unlink()
    report = load_report(WEAK)
    history = load_history(atlas, "3000000001")

    text = format_text(report, review(report), history=history, atlas_dir=atlas)

    assert "Form 483 data: scope unknown" in text


def test_command_line_and_json(atlas, capsys):
    assert main([str(WEAK), "--fei", "3000000001", "--atlas", str(atlas), "--json"]) == 0

    (result,) = json.loads(capsys.readouterr().out)
    assert result["plant_history"]["fei"] == "3000000001"
    by_check = {flag["check_id"]: flag["plant_history"] for flag in result["flags"]}
    assert by_check["RP002"]["inspections_citing_cite"] == ["8001"]
    assert by_check["RP001"]["letters_citing_section"] == [LETTER]
    assert by_check["RP004"] is None


def test_command_line_without_atlas_files(tmp_path, capsys):
    assert main([str(WEAK), "--fei", "3000000001", "--atlas", str(tmp_path)]) == 1
    assert "cannot read the plant's history" in capsys.readouterr().err
    with pytest.raises(HistoryError):
        load_history(tmp_path, "3000000001")
