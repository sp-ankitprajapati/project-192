import json

from conftest import FIXTURES

from p192.atlas.__main__ import main
from p192.common.jsonl import read_jsonl

SYNTHETIC = FIXTURES / "synthetic"
LETTERS_PATH = "/inspections-compliance-enforcement-and-criminal-investigations/warning-letters"
DRUG_LETTER = f"{LETTERS_PATH}/example-pharma-private-limited-999999-10012026"
DEVICE_LETTER = f"{LETTERS_PATH}/sample-devices-inc-888888-09222026"


def _serve_listing_and_letters(site):
    site.respond("/warning-letters", (SYNTHETIC / "listing.html").read_text())
    site.respond(DRUG_LETTER, (SYNTHETIC / "letter.html").read_text())
    site.respond(DEVICE_LETTER, "<article><p>device letter</p></article>")


def test_probe_list_fetch_summary_and_fixtures(site, make_client, tmp_path, capsys):
    _serve_listing_and_letters(site)
    client, _ = make_client()
    listing = site.base_url + "/warning-letters"
    refs, facts = tmp_path / "refs.jsonl", tmp_path / "facts.jsonl"

    assert main(["probe", "--listing-url", listing, "--probe-dir", str(tmp_path)], client) == 0
    assert "rows with letter links: 2" in capsys.readouterr().out
    assert (tmp_path / "warning-letters.html").exists()

    assert main(["list", "--listing-url", listing, "--out", str(refs)], client) == 0
    assert len(list(read_jsonl(refs))) == 2

    assert main(["fetch", "--refs", str(refs), "--out", str(facts)], client) == 0
    (fact,) = list(read_jsonl(facts))  # the device letter is not drug CGMP, so it is skipped
    assert fact["country"] == "India"
    assert site.hits[DEVICE_LETTER] == 0

    assert main(["summary", "--facts", str(facts)], client) == 0
    out = capsys.readouterr().out
    assert "letters: 1 (India: 1)" in out
    assert "211.192 (1)" in out

    fixture_dir = tmp_path / "fixtures"
    args = ["save-fixtures", "--facts", str(facts), "--fixture-dir", str(fixture_dir)]
    assert main(args, client) == 0
    assert (fixture_dir / "example-pharma-private-limited-999999-10012026.html").exists()
    index = json.loads((fixture_dir / "index.json").read_text())
    assert index[0]["cfr_sections"][0] == "211.192"


def test_list_can_page_through_a_json_endpoint(site, make_client, tmp_path):
    _serve_listing_and_letters(site)
    site.respond("/dt?start=0&length=100", (SYNTHETIC / "datatables.json").read_text())
    client, _ = make_client()
    refs = tmp_path / "refs.jsonl"

    args = [
        "list",
        "--listing-url",
        site.base_url + "/warning-letters",
        "--datatables-url",
        site.base_url + "/dt?start={start}&length={length}",
        "--out",
        str(refs),
    ]

    assert main(args, client) == 0
    assert [row["company"] for row in read_jsonl(refs)] == [
        "Example Pharma Private Limited",
        "Demo API Company",
    ]


def test_download_saves_the_body_once(site, make_client, tmp_path, capsys):
    site.respond("/export.xlsx", "PK fake workbook", content_type="application/vnd.ms-excel")
    client, _ = make_client()
    out = tmp_path / "probe" / "export.xlsx"
    args = ["download", site.base_url + "/export.xlsx", "--to", str(out)]

    assert main(args, client) == 0
    assert main(args, client) == 0

    assert out.read_text() == "PK fake workbook"
    assert site.hits["/export.xlsx"] == 1
    assert "(from cache)" in capsys.readouterr().out


def test_missing_input_fails_with_a_message_not_a_traceback(make_client, tmp_path, capsys):
    client, _ = make_client()

    assert main(["summary", "--facts", str(tmp_path / "none.jsonl")], client) == 1
    assert "run `fetch` first" in capsys.readouterr().err


def test_bot_protection_stops_the_run_with_exit_code_3(site, make_client, tmp_path, capsys):
    site.respond("/warning-letters", status=302, headers={"Location": "/apology_objects/x.html"})
    client, _ = make_client()

    args = ["probe", "--listing-url", site.base_url + "/warning-letters"]
    assert main([*args, "--probe-dir", str(tmp_path)], client) == 3
    assert "not retrying" in capsys.readouterr().err


def test_robots_block_stops_with_exit_code_2(site, make_client, tmp_path):
    site.respond("/robots.txt", "User-agent: *\nDisallow: /\n", content_type="text/plain")
    client, _ = make_client()

    args = ["probe", "--listing-url", site.base_url + "/warning-letters"]
    assert main([*args, "--probe-dir", str(tmp_path)], client) == 2
