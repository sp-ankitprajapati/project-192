from p192.atlas.__main__ import main
from p192.atlas.dashboard import Citation
from p192.atlas.letters import LetterFacts, LetterRef
from p192.atlas.sites import build_site_profiles
from p192.common.jsonl import read_jsonl, write_jsonl

BASE = "https://www.fda.gov/warning-letters/"
CGMP = "CGMP/Finished Pharmaceuticals/Adulterated"
CDER = "Center for Drug Evaluation and Research (CDER)"


def _ref(slug: str, company: str, date: str) -> LetterRef:
    return LetterRef(BASE + slug, company, date, date, CDER, CGMP)


def _facts(slug: str, fei: tuple[str, ...], country: str, state: str | None, *sections: str):
    return LetterFacts(
        url=BASE + slug,
        marcs_cms=None,
        fei_numbers=fei,
        country=country,
        indian_state=state,
        cfr_sections=(*sections, "211.34"),  # every mention, including the consultant advice
        cfr_citations=sections,
        ich_references=(),
        text_chars=1000,
        site_fei=fei[0] if fei else None,
        act_sections=("501(a)(2)(B)",),
        violation_sections=sections,
    )


REFS = [
    _ref("alpha-2024", "Alpha Pharma Limited", "2024-03-01"),
    _ref("alpha-2026", "Alpha Pharma Private Limited", "2026-05-02"),
    _ref("beta-2025", "Beta Labs", "2025-01-10"),
    _ref("gamma-2023", "Gamma API Co.", "2023-07-07"),
]
FACTS = [
    _facts("alpha-2024", ("3001",), "India", "Telangana", "211.192", "211.22"),
    _facts("alpha-2026", ("3001", "3009"), "India", "Telangana", "211.192", "211.68"),
    _facts("beta-2025", ("4002",), "China", None, "211.84"),
    _facts("gamma-2023", (), "India", "Gujarat", "211.100"),
]


def test_letters_group_by_first_fei_newest_first():
    profiles = build_site_profiles(REFS, FACTS)

    assert [p.key for p in profiles] == ["FEI 3001", "FEI 4002", "company: gamma api co."]
    alpha = profiles[0]
    assert alpha.companies == ("Alpha Pharma Private Limited", "Alpha Pharma Limited")
    assert alpha.fei_numbers == ("3001", "3009")
    assert [letter.letter_issue_date for letter in alpha.letters] == ["2026-05-02", "2024-03-01"]
    assert alpha.cfr_section_counts == {"211.192": 2, "211.22": 1, "211.68": 1}  # no 211.34
    assert alpha.act_section_counts == {"501(a)(2)(B)": 2}
    assert (alpha.country, alpha.indian_state) == ("India", "Telangana")
    assert alpha.letters[0].url == BASE + "alpha-2026"  # every count traces to a letter URL


def test_sites_command_filters_by_country(tmp_path, make_client, capsys):
    refs, facts, out = tmp_path / "refs.jsonl", tmp_path / "facts.jsonl", tmp_path / "sites.jsonl"
    write_jsonl(refs, REFS)
    write_jsonl(facts, FACTS)
    client, _ = make_client()

    args = ["sites", "--refs", str(refs), "--facts", str(facts), "--country", "India"]
    assert main([*args, "--out", str(out)], client) == 0

    rows = list(read_jsonl(out))
    assert [row["key"] for row in rows] == ["FEI 3001", "company: gamma api co."]
    assert rows[0]["letters"][0]["violation_sections"] == ["211.192", "211.68"]
    printed = capsys.readouterr().out
    assert "2 sites in India, 3 letters" in printed
    assert "2026-05-02 | Alpha Pharma Private Limited | Telangana | FEI 3001" in printed
    assert (
        "2 letters; violations cite 21 CFR 211.192, 211.68, 211.22; FD&C Act 501(a)(2)(B)"
        in printed
    )


def _citation(inspection: str, fei: str, reference: str, date: str, firm: str = "Alpha Pharma"):
    # FDA leaves State empty for Indian plants (run 42208549288), so the tests do too
    section = reference.split()[-1].split("(")[0] if reference.startswith("21 CFR") else None
    return Citation(inspection, fei, firm, "Hyderabad", None, "India", date, 2025, "Drugs",
                    "2027", reference, section, "short", "long")  # fmt: skip


def test_form483_inspections_join_on_each_plants_own_fei():
    citations = [
        _citation("9100", "3001", "21 CFR 211.192", "2025-06-01"),  # Alpha's own plant
        _citation("9100", "3001", "21 CFR 211.22(d)", "2025-06-01"),
        _citation("9100", "3001", "21 CFR 211.192", "2025-06-01"),  # same section twice
        # 3009 is named in Alpha's 2026 letter but is another plant: it keeps its own inspection
        _citation("9001", "3009", "21 CFR 211.67(a)", "2024-11-11", firm="Alpha Unit II"),
        _citation("5005", "5555", "21 CFR 211.67(a)", "2024-02-02", firm="Delta Labs"),
    ]

    profiles = build_site_profiles(REFS, FACTS, citations)

    by_key = {p.key: p for p in profiles}
    alpha = by_key["FEI 3001"]
    assert [i.inspection_id for i in alpha.form483_inspections] == ["9100"]
    assert alpha.form483_section_counts == {"211.192": 1, "211.22": 1}  # inspections, not mentions
    assert alpha.last_activity == "2026-05-02"  # the letter is newer than the inspection
    unit_two = by_key["FEI 3009"]
    assert [i.inspection_id for i in unit_two.form483_inspections] == ["9001"]
    assert sum(len(p.form483_inspections) for p in profiles) == 3  # none counted twice
    delta = by_key["FEI 5555"]  # a 483 but no warning letter
    assert (delta.companies, delta.letters) == (("Delta Labs",), ())
    # no State from FDA, so the state comes from the city, a hub the atlas knows
    assert (delta.city, delta.indian_state) == ("Hyderabad", "Telangana")
    assert delta.last_activity == "2024-02-02"
