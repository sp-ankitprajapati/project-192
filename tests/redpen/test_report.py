from conftest import FIXTURES

from p192.redpen.report import canonical_section, load_report, parse_report


def test_headings_map_to_canonical_sections():
    assert canonical_section("Root Cause Analysis") == "root_cause"
    assert canonical_section("CAPA effectiveness check") == "effectiveness"
    assert canonical_section("Summary and conclusion") == "conclusion"
    assert canonical_section("Impact assessment") == "impact"
    assert canonical_section("Deviation DEV-0001") is None


def test_paragraphs_are_numbered_and_tagged():
    report = load_report(FIXTURES / "synthetic" / "investigations" / "weak_human_error.md")

    assert report.doc_id == "weak_human_error.md"
    assert [p.section for p in report.paragraphs] == [
        "description",
        "investigation",
        "root_cause",
        "capa",
        "capa",
        "conclusion",
    ]
    assert report.paragraphs[0].number == 1
    assert report.paragraphs[0].text.startswith("During granulation of Batch X-101")
    assert report.section("capa")[1].text.startswith("All operators")


def test_form_style_labels_and_comments():
    text = "<!-- ignored -->\nRoot cause: Operator error.\n\nCAPA:\nRetrain the operator.\n"
    report = parse_report(text, doc_id="form.txt")

    assert [(p.section, p.text) for p in report.paragraphs] == [
        ("root_cause", "Operator error."),
        ("capa", "Retrain the operator."),
    ]


def test_ordinary_sentences_with_colons_are_not_headings():
    report = parse_report("Note: the scale was calibrated.", doc_id="x")
    assert [(p.section, p.text) for p in report.paragraphs] == [
        ("", "Note: the scale was calibrated.")
    ]
