import pytest

from p192.atlas.cfr import find_cfr_citations, find_ich_references, section_counts


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("batches to meet specifications (21 CFR 211.192).", ["211.192"]),
        ("as required by 21 C.F.R. § 211.22(d) and", ["211.22(d)"]),
        ("see 21 CFR 211.165(a) and 211.192, and did not", ["211.165(a)", "211.192"]),
        ("21 CFR 211.67(a), 211.67(b), and 211.182.", ["211.67(a)", "211.67(b)", "211.182"]),
        ("described in 21 CFR 211.84(d)(1) and (2).", ["211.84(d)(1)"]),
        ("21 CFR 210.1(b) and 21 CFR 211.100(a)", ["210.1(b)", "211.100(a)"]),
        ("as required by § 211.68(b).", ["211.68(b)"]),
        ("electronic records under 21 CFR 11.10(e)", ["11.10(e)"]),
        ("See 21 CFR parts 210 and 211.", []),
        ("21 CFR Part 11 applies", []),
        ("section 501(a)(2)(B) of the FD&C Act, 21 U.S.C. 351(a)(2)(B)", []),
    ],
)
def test_finds_cfr_citations(text, expected):
    assert [c.key for c in find_cfr_citations(text)] == expected


def test_citation_fields():
    (citation,) = find_cfr_citations("(21 CFR 211.22(d))")

    assert citation.title == 21
    assert citation.part == 211
    assert citation.section_key == "211.22"
    assert str(citation) == "21 CFR 211.22(d)"


def test_section_counts_ignore_paragraphs():
    text = "21 CFR 211.192; 21 CFR 211.22(d); 21 CFR 211.22(a); 21 CFR 211.192"
    assert section_counts(find_cfr_citations(text)) == {"211.192": 2, "211.22": 2}


def test_finds_ich_references():
    text = "apply ICH Q9(R1) and ICH Q10; see also ich q7 and ICH Q7A"
    assert [r.code for r in find_ich_references(text)] == ["Q9(R1)", "Q10", "Q7", "Q7A"]
