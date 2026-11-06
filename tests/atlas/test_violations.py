"""Numbered violations in real FDA warning letters (saved 2026-11-06) and synthetic edge cases.

Expected values were checked by hand against the text of each letter.
"""

from conftest import FIXTURES

from p192.atlas.violations import find_violations
from p192.common.html import html_to_text

REAL = FIXTURES / "fda"
INVESTIGATE = (
    "Your firm failed to thoroughly investigate any unexplained discrepancy or failure of a batch "
    "or any of its components to meet any of its specifications, whether or not the batch has "
    "already been distributed (21 CFR 211.192)."
)


def _letter(name: str) -> str:
    return html_to_text((REAL / f"{name}.html").read_text(encoding="utf-8"))


def test_sun_pharma_five_violations_with_their_rules():
    violations = find_violations(_letter("sun-pharmaceutical-industries-ltd-636199-10162023"))

    assert [v.number for v in violations] == [1, 2, 3, 4, 5]
    assert [v.heading_sections for v in violations] == [
        ("211.113",),
        ("211.42",),
        ("211.63",),
        ("211.192",),
        ("211.67",),
    ]
    investigation = violations[3]
    assert investigation.heading == INVESTIGATE
    assert investigation.passage.startswith(INVESTIGATE)
    assert "Your investigations into water leaks in your cleanroom were inadequate" in (
        investigation.passage
    )
    assert "Your firm failed to clean, maintain" not in investigation.passage  # violation 5
    # the last violation stops where the letter's closing sections begin
    last = violations[-1]
    assert last.passage.endswith("strength, quality, and purity of all products")
    assert "Ineffective Quality Systems" not in last.passage


def test_viatris_investigation_violation_ends_before_closing_sections():
    violations = find_violations(_letter("viatris-inc-690897-12192024"))

    assert [(v.number, v.heading_sections) for v in violations] == [
        (1, ("211.22",)),
        (2, ("211.192",)),
    ]
    assert violations[1].heading == INVESTIGATE
    assert violations[1].passage.endswith("evaluate the effectiveness of your laboratory system.")
    assert "Ineffective Quality Systems" not in violations[1].passage


def test_hikal_api_letter_numbers_violations_without_part_211_rules():
    violations = find_violations(_letter("hikal-limited-709370-08202025"))

    assert [v.heading for v in violations] == [
        "Failure of your quality unit to ensure that quality-related complaints are "
        "investigated and resolved.",
        "Failure to have a system for evaluating suppliers of critical materials.",
    ]
    assert all(v.sections == () for v in violations)


def test_numbered_lists_inside_a_violation_are_not_violations():
    text = (
        "CGMP Violations\n\n"
        f"1. {INVESTIGATE}\n\n"
        "Your investigation was inadequate:\n\n"
        "1. Neither source supports your root cause.\n\n"
        "2. Your study used a fresh solution.\n\n"
        "2. Your firm failed to establish an adequate quality unit (21 CFR 211.22(d)).\n\n"
        "Findings.\n\n"
        "Data Integrity Remediation\n\n"
        "Your quality system does not ensure data integrity.\n"
    )
    violations = find_violations(text)

    assert [(v.number, v.heading_sections) for v in violations] == [
        (1, ("211.192",)),
        (2, ("211.22",)),
    ]
    assert "2. Your study used a fresh solution." in violations[0].passage
    assert violations[1].passage.endswith("Findings.")


def test_rules_cited_inside_a_violation_count_for_the_passage_not_the_heading():
    text = (
        "1. Your firm's quality control unit failed to exercise its responsibility (21 CFR 211.22)."
        "\n\nYour QU failed to ensure:\n\n"
        "Adequate review of production records before a batch is released (21 CFR 211.192)\n\n"
        "Conclusion\n\nThe violations cited in this letter are not all-inclusive.\n"
    )
    (violation,) = find_violations(text)

    assert violation.heading_sections == ("211.22",)
    assert violation.sections == ("211.22", "211.192")
    assert "not all-inclusive" not in violation.passage


def test_letter_without_numbered_violations_gives_none():
    text = "This warning letter summarizes significant deviations.\n\nConclusion\n\nCorrect them.\n"
    assert find_violations(text) == []
