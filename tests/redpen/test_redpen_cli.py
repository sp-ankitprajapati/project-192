import json
from dataclasses import asdict

from conftest import FIXTURES

from p192.redpen.__main__ import PRECEDENT_NOTE, main, precedent_lines
from p192.redpen.checks import Flag
from p192.redpen.precedents import PrecedentScope, PrecedentSet, load_precedents

INVESTIGATIONS = FIXTURES / "synthetic" / "investigations"


def test_text_output_shows_flags_evidence_questions_and_rules(capsys):
    assert main([str(INVESTIGATIONS / "weak_human_error.md")]) == 0
    out = capsys.readouterr().out

    assert "4 flag(s) (2 major, 2 minor)" in out
    assert "[MAJOR] RP001" in out
    assert "Evidence (weak_human_error.md, paragraph 3): Human error." in out
    assert "Question:" in out
    assert "Rule: 21 CFR 211.192, Production record review." in out
    assert "It does not approve, reject or close anything." in out


def test_json_output_includes_rule_cards(capsys):
    paths = [str(INVESTIGATIONS / "oos_retest.md"), str(INVESTIGATIONS / "thorough.md")]
    assert main([*paths, "--json"]) == 0
    oos, thorough = json.loads(capsys.readouterr().out)

    assert [f["check_id"] for f in oos["flags"]] == ["RP006"]
    assert set(oos["rules"]) == {"FDA-OOS-2022", "21CFR211.192"}
    assert thorough["flags"] == []


def test_text_output_shows_precedent_counts_beside_their_scope(capsys):
    assert main([str(INVESTIGATIONS / "weak_human_error.md")]) == 0
    lines = capsys.readouterr().out.splitlines()
    found = load_precedents()

    counts = [line for line in lines if "letters that cite 21 CFR 211.192" in line]
    assert len(counts) == 2  # RP001 and RP002; RP004 and RP005 rest on ICH Q10
    assert all(f"Scope: {found.scope.scope}." in line for line in counts)
    assert counts[0].startswith(
        f"  FDA precedent ({found.scope.topics['RP001']}): {found.letters('RP001')} of 15 letters"
    )
    example = lines[lines.index(counts[0]) + 1]
    # the human-error flag quotes a letter that names analyst or human error, not just the newest
    named = next(p for p in found.for_check("RP001") if "analyst error" in p.excerpt)
    assert example.startswith(f"  E.g. {named.company} (FEI {named.fei}), MARCS-CMS")
    assert f'violation {named.violation}: "{named.excerpt}" {named.url}' in example
    # and no sentence is quoted under two flags of the same report
    examples = [line for line in lines if line.startswith("  E.g. ")]
    quotes = [line.split(': "', 1)[1] for line in examples]
    assert len(examples) == 2 and len(set(quotes)) == 2
    none = [line for line in lines if line.startswith("  FDA precedent: none in v1.")]
    assert len(none) == 2
    assert "this one rests on ICH Q10, section 3.2.2." in none[0]
    assert PRECEDENT_NOTE in lines


def test_precedent_lines_with_no_matching_letters_still_give_the_scope():
    scope = PrecedentScope("letters about X", "211.192", 10, 4, {"RP003": "no conclusion"})
    flag = Flag("RP003", "major", "t", "e", "q", ("21CFR211.192",), ())
    lines = precedent_lines(flag, PrecedentSet(scope, ()))
    # RP003's precedents make a related point (conclusions without support), and say so
    assert lines == [
        "  FDA precedent on a related point (no conclusion): 0 of 4 letters that cite "
        "21 CFR 211.192 as a numbered violation. Scope: letters about X."
    ]


def test_json_output_includes_full_precedent_records_and_their_scope(capsys):
    assert main([str(INVESTIGATIONS / "oos_retest.md"), "--json"]) == 0
    (result,) = json.loads(capsys.readouterr().out)
    found = load_precedents()

    (flag,) = result["flags"]
    assert flag["precedents"] == [asdict(p) for p in found.for_check("RP006")]
    assert set(flag["precedents"][0]) == {
        "check_id", "section", "company", "fei", "marcs_cms", "letter_date", "url",
        "violation", "excerpt",
    }  # fmt: skip
    assert result["precedent_scope"]["scope"] == found.scope.scope
    assert result["precedent_scope"]["letters_with_section_violation"] == 15
