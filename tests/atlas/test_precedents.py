"""Red pen precedents: topic patterns, and the committed file regenerated from real letters.

The committed `src/p192/redpen/precedents.jsonl` was generated from the 55 letters of atlas run
42180018472 (branch `atlas/run-5`), and every one of its matches was checked by hand. The Sun
Pharma and Viatris letters are also saved in tests/fixtures/fda/, so their records are rebuilt
here from the pages and must equal the committed ones.
"""

import json
from importlib import resources

import pytest
from conftest import FIXTURES

from p192.atlas.__main__ import main
from p192.atlas.letters import LetterRef
from p192.atlas.precedents import (
    TOPICS,
    Precedent,
    find_precedents,
    match_topic,
    sentences,
    stable_order,
)
from p192.common.html import html_to_text
from p192.common.jsonl import read_jsonl
from p192.redpen.precedents import load_precedents

REAL = FIXTURES / "fda"
ROWS = REAL / "warning-letter-rows.jsonl"  # listing rows for 3 fixture letters, from run-5
COMMITTED = load_precedents()
COMMITTED_META = json.loads(
    (resources.files("p192.redpen") / "precedents.meta.json").read_text(encoding="utf-8")
)
SUN = "sun-pharmaceutical-industries-ltd-636199-10162023"
VIATRIS = "viatris-inc-690897-12192024"
HIKAL = "hikal-limited-709370-08202025"
TOPIC = {topic.check_id: topic for topic in TOPICS}


def _fixture_letters() -> list[tuple[LetterRef, str]]:
    letters = []
    for row in read_jsonl(ROWS):
        ref = LetterRef(**row)
        name = ref.url.rsplit("/", 1)[-1]
        letters.append((ref, html_to_text((REAL / f"{name}.html").read_text(encoding="utf-8"))))
    return letters


def test_regenerated_sun_and_viatris_records_match_the_committed_file():
    run = find_precedents(_fixture_letters(), section="211.192", country="India")
    urls = {p.url for p in run.precedents}
    committed = [p for p in COMMITTED.records if p.url in urls]

    assert {url.rsplit("/", 1)[-1] for url in urls} == {SUN, VIATRIS}  # Hikal cites no Part 211
    assert list(run.precedents) == committed
    # checked by hand against the letters
    assert [(p.check_id, p.company, p.violation) for p in run.precedents] == [
        ("RP001", "Viatris, Inc.", 2),
        ("RP002", "Sun Pharmaceutical Industries Ltd.", 4),
        ("RP003", "Viatris, Inc.", 2),
        ("RP006", "Viatris, Inc.", 2),
        ("RP007", "Sun Pharmaceutical Industries Ltd.", 4),
    ]
    sun = run.precedents[1]
    assert (sun.fei, sun.marcs_cms, sun.letter_date) == ("3002809586", "636199", "2023-10-16")
    assert sun.excerpt == (
        "Your investigations into water leaks in your cleanroom were inadequate because they "
        "lacked appropriate CAPA and failed to extend to other potentially affected batches."
    )
    assert run.letters_in_scope == 3
    assert run.letters_with_section_violation == 2


def test_excerpts_quote_the_letter_verbatim():
    texts = {ref.url: text for ref, text in _fixture_letters()}
    regenerated = find_precedents(_fixture_letters(), "211.192", "India").precedents
    for precedent in regenerated:
        assert precedent.excerpt in texts[precedent.url]


def test_committed_file_is_in_stable_order_and_agrees_with_its_metadata():
    records = COMMITTED.records
    meta = COMMITTED_META

    assert list(records) == stable_order(records)
    assert meta["records"] == len(records)
    assert meta["topics"] == {topic.check_id: topic.label for topic in TOPICS}
    assert meta["letters_by_check"] == {
        check_id: len({p.url for p in records if p.check_id == check_id})
        for check_id in meta["topics"]
    }
    assert all(p.section == meta["section"] == "211.192" for p in records)
    assert all(p.url.startswith("https://www.fda.gov/") and p.fei for p in records)
    # counts verified against the run's own tables (docs/runs/atlas-run-42180018472.txt)
    assert (meta["letters_read"], meta["letters_in_scope"]) == (55, 54)
    assert (meta["letters_citing_section"], meta["letters_with_section_violation"]) == (16, 15)
    assert meta["scope"] == (
        "FDA warning letters to Indian drug plants found by FDA's search for 'India', "
        "May 2021 to Oct 2026, atlas run 42180018472"
    )


@pytest.mark.parametrize(
    ("check_id", "sentence"),
    [
        ("RP001", "You concluded that the most probable cause was analyst error."),
        ("RP001", "Neither of the scientific publication sources cited in your investigation "
         "support your root cause."),
        ("RP002", "You also failed to extend your investigations to other potentially affected "
         "batches."),
        ("RP003", "These investigations were closed without identifying the particles or their "
         "sources."),
        ("RP007", "You failed to conduct adequate investigations and to implement effective "
         "corrective actions and preventive actions (CAPA) to prevent recurrence."),
    ],
)  # fmt: skip
def test_topic_patterns_match_fdas_findings(check_id, sentence):
    assert match_topic(TOPIC[check_id], sentence) == sentence


@pytest.mark.parametrize(
    ("check_id", "sentence"),
    [
        # names the topic without finding fault (Eugia 2024)
        ("RP001", "Well-documented, thorough, and scientifically sound investigations are "
         "necessary to identify the root cause and implement effective CAPA."),
        # "failures" and "extended-release" are not a failure to extend (Glenmark 2025)
        ("RP002", "There were several dissolution failures for potassium chloride "
         "extended-release (ER) capsules during stability testing."),
        # proposing a CAPA is not lacking one (Glenmark 2025)
        ("RP007", "You proposed changes to the master batch record parameters as your "
         "corrective action and preventative action (CAPA)."),
    ],
)  # fmt: skip
def test_topic_patterns_skip_sentences_that_find_no_fault(check_id, sentence):
    assert match_topic(TOPIC[check_id], sentence) is None


def test_set_aside_results_need_an_oos_context():
    retest = "You retested the sample and released the batch."
    assert match_topic(TOPIC["RP006"], retest) is None
    assert match_topic(TOPIC["RP006"], f"The assay result was OOS. {retest}") == retest


def test_sentences_are_exact_and_keep_abbreviations():
    text = "Batches for the U.S. market were affected. See No. 3, e.g. the assay.\nNext line"
    assert sentences(text) == [
        "Batches for the U.S. market were affected.",
        "See No. 3, e.g. the assay.",
        "Next line",
    ]


class _NoNetwork:
    def get(self, url):
        raise AssertionError(f"precedents must not fetch {url}")


def test_cli_writes_records_and_scope_from_saved_pages_only(tmp_path, capsys):
    out = tmp_path / "precedents.jsonl"
    args = [
        "precedents", "--section", "211.192", "--country", "India", "--refs", str(ROWS),
        "--pages", str(REAL), "--scope", "three fixture letters", "--out", str(out),
    ]  # fmt: skip
    assert main(args, client=_NoNetwork()) == 0

    printed = capsys.readouterr().out
    assert "read 3 letters; 3 about plants in India" in printed
    assert "heading a numbered violation in 2" in printed
    written = [Precedent(**row) for row in read_jsonl(out)]
    assert written == [p for p in COMMITTED.records if p.url.endswith((SUN, VIATRIS))]
    meta = json.loads((tmp_path / "precedents.meta.json").read_text(encoding="utf-8"))
    assert meta["scope"] == "three fixture letters"
    assert meta["letters_by_check"]["RP002"] == 1


def test_cli_refuses_when_a_letter_page_is_missing(tmp_path, capsys):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / f"{SUN}.html").write_text((REAL / f"{SUN}.html").read_text(encoding="utf-8"))
    out = tmp_path / "precedents.jsonl"
    args = [
        "precedents", "--section", "211.192", "--country", "India", "--refs", str(ROWS),
        "--pages", str(pages), "--scope", "x", "--out", str(out),
    ]  # fmt: skip
    assert main(args, client=_NoNetwork()) == 1
    assert "2 of 3 drug CGMP letters" in capsys.readouterr().err
    assert not out.exists()
