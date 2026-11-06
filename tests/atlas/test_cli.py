import json
import urllib.parse

from conftest import FIXTURES

from p192.atlas.__main__ import main
from p192.common.jsonl import read_jsonl

SYNTHETIC = FIXTURES / "synthetic"
REAL = FIXTURES / "fda"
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
    assert "(1 downloaded, 0 from cache)" in capsys.readouterr().out
    assert main(["fetch", "--refs", str(refs), "--out", str(facts)], client) == 0
    assert "(0 downloaded, 1 from cache)" in capsys.readouterr().out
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


def test_list_pages_through_fdas_json_endpoint_with_a_search(site, make_client, tmp_path, capsys):
    # Real pages saved on 2026-11-06: the listing page and the first JSON page for "India".
    site.respond("/warning-letters", (REAL / "listing.html").read_text())
    india_page = (REAL / "datatables-india.json").read_text()
    empty_page = json.dumps({"draw": 1, "recordsTotal": 96, "recordsFiltered": 96, "data": []})
    for page in (india_page, empty_page):
        site.respond("/datatables/views/ajax", page, content_type="application/json")
    client, _ = make_client()
    refs = tmp_path / "refs.jsonl"
    listing = site.base_url + "/warning-letters"
    args = ["list", "--listing-url", listing, "--search", "India", "--page-size", "10"]

    assert main([*args, "--out", str(refs)], client) == 0

    rows = list(read_jsonl(refs))
    assert len(rows) == 10
    assert rows[0]["company"] == "Pritam International Private Limited"
    assert rows[0]["url"].endswith("/pritam-international-private-limited-738079-10272026")
    assert (rows[0]["letter_issue_date"], rows[0]["posted_date"]) == ("2026-10-27", "2026-11-03")
    out = capsys.readouterr().out
    assert "FDA reports 96 matching letters for 'India'" in out
    assert "wrote 10 letters (9 drug CGMP)" in out
    queries = [
        urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        for path in site.hits
        if path.startswith("/datatables/")
    ]
    assert [query["start"] for query in queries] == [["0"], ["10"]]
    assert all(query["search_api_fulltext"] == ["India"] for query in queries)
    assert all(query["view_name"] == ["warning_letter_solr_index"] for query in queries)


def test_list_without_a_json_endpoint_reads_the_html_table(site, make_client, tmp_path, capsys):
    _serve_listing_and_letters(site)
    client, _ = make_client()
    listing = site.base_url + "/warning-letters"

    args = ["list", "--listing-url", listing, "--search", "India", "--out", str(tmp_path / "r")]
    assert main(args, client) == 1
    assert "no search endpoint" in capsys.readouterr().err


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


def test_seed_cache_lets_a_fresh_machine_skip_saved_letters(site, make_client, tmp_path, capsys):
    _serve_listing_and_letters(site)
    client, _ = make_client()
    listing = site.base_url + "/warning-letters"
    refs, facts, pages = tmp_path / "refs.jsonl", tmp_path / "facts.jsonl", tmp_path / "pages"
    main(["list", "--listing-url", listing, "--out", str(refs)], client)
    main(["fetch", "--refs", str(refs), "--out", str(facts)], client)
    main(["save-fixtures", "--facts", str(facts), "--fixture-dir", str(pages)], client)
    capsys.readouterr()

    fresh, _ = make_client(cache_dir=tmp_path / "fresh-cache")  # another machine, empty cache
    assert main(["seed-cache", "--pages", str(pages)], fresh) == 0
    assert main(["fetch", "--refs", str(refs), "--out", str(facts)], fresh) == 0

    out = capsys.readouterr().out
    assert "seeded the cache with 1 saved pages" in out
    assert "(0 downloaded, 1 from cache)" in out
    assert site.hits[DRUG_LETTER] == 1  # fetched once, ever
    assert fresh.network_requests == 0


def test_list_refresh_checks_the_listing_again(site, make_client, tmp_path):
    _serve_listing_and_letters(site)
    client, _ = make_client()
    args = ["list", "--listing-url", site.base_url + "/warning-letters"]
    args += ["--out", str(tmp_path / "refs.jsonl")]

    main(args, client)
    main(args, client)
    assert site.hits["/warning-letters"] == 1
    main([*args, "--refresh"], client)
    assert site.hits["/warning-letters"] == 2
