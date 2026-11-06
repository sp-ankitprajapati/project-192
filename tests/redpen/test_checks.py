import pytest
from conftest import FIXTURES

from p192.redpen.checks import review
from p192.redpen.precedents import PrecedentScope, PrecedentSet
from p192.redpen.report import load_report, parse_report
from p192.redpen.rules import RULES

INVESTIGATIONS = FIXTURES / "synthetic" / "investigations"


def _ids(text: str) -> list[str]:
    return [f.check_id for f in review(parse_report(text, doc_id="t"))]


def test_weak_report_gets_the_expected_flags():
    report = load_report(INVESTIGATIONS / "weak_human_error.md")
    flags = review(report)

    assert [f.check_id for f in flags] == ["RP001", "RP002", "RP004", "RP005"]
    human_error = flags[0]
    assert human_error.severity == "major"
    assert [e.paragraph for e in human_error.evidence] == [3]  # the root-cause paragraph
    assert human_error.evidence[0].doc_id == "weak_human_error.md"
    assert flags[1].evidence[0].paragraph is None  # a missing assessment cites the whole report


def test_oos_retest_report_flags_only_the_set_aside_result():
    flags = review(load_report(INVESTIGATIONS / "oos_retest.md"))

    assert [f.check_id for f in flags] == ["RP006"]
    assert "invalidated" in flags[0].evidence[0].excerpt
    assert flags[0].rules == ("FDA-OOS-2022", "21CFR211.192")


def test_thorough_report_has_no_flags():
    assert review(load_report(INVESTIGATIONS / "thorough.md")) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Root cause: human error.\nOther batches were reviewed.\nCAPA: SOP revised.\n"
            "Effectiveness check planned.\nConclusion: closed.",
            ["RP001"],
        ),
        (
            "Root cause: human error, after equipment and materials were ruled out.\n"
            "Other batches were reviewed.\nCAPA: SOP revised.\nEffectiveness check planned.\n"
            "Conclusion: closed.",
            [],
        ),
        (
            "Root cause: worn seal.\nOther batches were reviewed.\nCAPA: seal replaced.\n"
            "Effectiveness check planned.",
            ["RP003"],
        ),
        ("Root cause: worn seal.\nOther batches were reviewed.\nConclusion: closed.", ["RP007"]),
        (
            "OOS assay result. Retest passed.\nThe assignable cause was a dilution error.\n"
            "Other batches were reviewed.\nCAPA: SOP revised.\nEffectiveness check planned.\n"
            "Conclusion: closed.",
            [],
        ),
    ],
)
def test_individual_checks(text, expected):
    assert _ids(text) == expected


def test_every_cited_rule_exists_and_paraphrases_say_so():
    for name in ("weak_human_error.md", "oos_retest.md"):
        for flag in review(load_report(INVESTIGATIONS / name)):
            assert flag.rules
            assert all(rule_id in RULES for rule_id in flag.rules)
    for rule in RULES.values():
        assert rule.summary.startswith("Paraphrase:")
        assert rule.url.startswith("https://")
        if rule.quote:
            assert "quote checked" in rule.checked


def test_flags_carry_their_checks_precedents():
    flags = {f.check_id: f for f in review(load_report(INVESTIGATIONS / "weak_human_error.md"))}

    assert flags["RP001"].precedents
    assert {p.check_id for p in flags["RP001"].precedents} == {"RP001"}
    assert flags["RP004"].precedents == ()  # ICH Q10 checks get none in v1


def test_review_uses_the_precedents_it_is_given():
    empty = PrecedentSet(PrecedentScope("none", "211.192", 0, 0, {}), ())
    flags = review(load_report(INVESTIGATIONS / "weak_human_error.md"), precedents=empty)
    assert all(f.precedents == () for f in flags)
