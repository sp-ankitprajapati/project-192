from conftest import FIXTURES

from p192.redpen.__main__ import FORM483_NOTE, format_text, to_json
from p192.redpen.checks import review
from p192.redpen.form483 import CHECK_OBSERVATIONS, load_form483
from p192.redpen.report import load_report

WEAK = FIXTURES / "synthetic" / "investigations" / "weak_human_error.md"


def test_every_linked_observation_is_in_the_committed_baseline():
    baseline = load_form483()

    assert baseline.source["fiscal_year"] == 2025
    assert baseline.source["tab"] == "Drugs"
    for check_id, link in CHECK_OBSERVATIONS.items():
        assert link.fit in ("matching", "related")
        found = baseline.for_check(check_id)
        assert found is not None, check_id
        assert found[1].reference == "21 CFR 211.192"
    # the two ICH Q10 checks have no Form 483 observation
    assert baseline.for_check("RP004") is None
    assert baseline.for_check("RP005") is None


def test_text_output_gives_the_count_rank_and_source():
    report = load_report(WEAK)
    text = format_text(report, review(report))

    assert (
        'Form 483 baseline (matching observation): FDA cite 2028 "Extent of discrepancy, '
        'failure investigations" (21 CFR 211.192), cited 9 times in FY2025, rank 63 of 316'
    ) in text
    assert "cite 2027" in text and "rank 2 of 316" in text  # RP001, related
    assert "713 drug 483s in FDA's system" in text
    assert "https://www.fda.gov/media/190190/download?attachment" in text
    assert FORM483_NOTE in text


def test_json_output_carries_each_flags_observation_and_the_source():
    report = load_report(WEAK)
    data = to_json(report, review(report))

    by_check = {flag["check_id"]: flag["form483"] for flag in data["flags"]}
    assert by_check["RP002"]["cite_id"] == "2028"
    assert by_check["RP002"]["fit"] == "matching"
    assert by_check["RP004"] is None
    assert data["form483_source"]["form_483s_issued"] == 713
