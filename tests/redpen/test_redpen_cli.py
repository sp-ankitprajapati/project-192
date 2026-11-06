import json

from conftest import FIXTURES

from p192.redpen.__main__ import main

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
