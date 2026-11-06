"""FDA Data Dashboard client, against a local fake API. The replies are synthetic, shaped like
the examples in FDA's API documentation (https://datadashboard.fda.gov/oii/api/index.htm); no
real reply has been seen yet."""

import json

import pytest

from p192.atlas.__main__ import main
from p192.atlas.dashboard import (
    Credentials,
    DashboardError,
    citations_request,
    credentials_from_env,
    fetch_citations,
)
from p192.common.jsonl import read_jsonl

CREDENTIALS = Credentials("qa@example.org", "synthetic-key-123")


def _row(inspection: int, fei: int, cite: int, reference: str, date: str, **extra) -> dict:
    row = {
        "InspectionID": inspection,
        "FEINumber": fei,
        "LegalName": "Example Pharma Private Limited",
        "City": "Vadodara",
        "State": "Gujarat",
        "CountryName": "India",
        "InspectionEndDate": date,
        "FiscalYear": 2025,
        "ProgramArea": "Drugs",
        "CitationID": cite,
        "ActCFRNumber": reference,
        "ShortDescription": "Investigations of discrepancies, failures",
        "LongDescription": "There is a failure to thoroughly review ...",
    }
    return {**row, **extra}


def _reply(rows: list[dict], total: int | None = None, code: int = 400, **extra) -> str:
    body = {"statuscode": code, "message": "Success.", "resultcount": len(rows), "result": rows}
    if total is not None:
        body["totalrecordcount"] = total
    return json.dumps({**body, **extra})


def test_credentials_come_from_the_environment_and_never_show_the_key():
    env = {"FDA_DASHBOARD_USER": "qa@example.org", "FDA_DASHBOARD_KEY": "k"}

    assert credentials_from_env(env) == Credentials("qa@example.org", "k")
    assert credentials_from_env({"FDA_DASHBOARD_USER": "qa@example.org"}) is None
    assert "synthetic-key-123" not in repr(CREDENTIALS)


def test_request_body_follows_fdas_documented_shape():
    first = citations_request({"CountryName": ["India"]}, start=1, rows=5000, with_total=True)
    later = citations_request({"CountryName": ["India"]}, start=5001, rows=5000, with_total=False)

    assert first["filters"] == {"CountryName": ["India"]}
    assert (first["sort"], first["sortorder"], first["start"], first["rows"]) == (
        "InspectionEndDate",
        "DESC",
        1,
        5000,
    )
    assert first["returntotalcount"] is True
    assert "returntotalcount" not in later  # FDA: ask for the total on the first page only
    assert "FEINumber" in first["columns"] and "ActCFRNumber" in first["columns"]


def test_pages_through_results_with_credentials_in_headers(site, make_client):
    site.respond("/v1/inspections_citations", _reply(
        [_row(9001, 3000000001, 2027, "21 CFR 211.192", "2025-03-14"),
         _row(9001, 3000000001, 1105, "21 CFR 211.22(d)", "2025-03-14")], total=3))  # fmt: skip
    site.respond("/v1/inspections_citations", _reply(
        [_row(8001, 3000000002, 2028, "21 CFR 211.192", "2024-01-09")]))  # fmt: skip
    client, _ = make_client()

    pull = fetch_citations(
        client,
        CREDENTIALS,
        {"CountryName": ["India"]},
        rows=2,
        url=site.base_url + "/v1/inspections_citations",
    )
    found, total = pull.citations, pull.total

    assert total == 3
    assert pull.fetched_at  # when FDA answered
    assert [(c.inspection_id, c.fei, c.section) for c in found] == [
        ("9001", "3000000001", "211.192"),
        ("9001", "3000000001", "211.22"),
        ("8001", "3000000002", "211.192"),
    ]
    assert [json.loads(body)["start"] for _, _, body in site.posts] == [1, 3]
    _, headers, _ = site.posts[0]
    assert headers["Authorization-User"] == "qa@example.org"
    assert headers["Authorization-Key"] == "synthetic-key-123"


def test_an_fda_error_is_raised_and_not_cached(site, make_client):
    refused = json.dumps({"statuscode": 401, "message": "Not Authorized"})
    site.respond("/v1/inspections_citations", refused, content_type="application/json")
    client, _ = make_client()
    url = site.base_url + "/v1/inspections_citations"

    for _ in range(2):
        with pytest.raises(DashboardError, match="401: Not Authorized"):
            fetch_citations(client, CREDENTIALS, {"CountryName": ["India"]}, url=url)
    assert len(site.posts) == 2


def test_no_results_is_an_empty_list(site, make_client):
    site.respond("/v1/inspections_citations", _reply([], code=412))
    client, _ = make_client()
    url = site.base_url + "/v1/inspections_citations"

    pull = fetch_citations(client, CREDENTIALS, {"FEINumber": [1]}, url=url)
    assert (pull.citations, pull.total) == ([], 0)


def test_command_without_credentials_says_what_to_set(make_client, monkeypatch, capsys):
    monkeypatch.delenv("FDA_DASHBOARD_USER", raising=False)
    monkeypatch.delenv("FDA_DASHBOARD_KEY", raising=False)
    client, _ = make_client()

    assert main(["citations", "--country", "India"], client) == 4
    assert "FDA_DASHBOARD_USER" in capsys.readouterr().err
    assert client.network_requests == 0


def test_command_writes_citations_and_counts_inspections(
    site, make_client, monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv("FDA_DASHBOARD_USER", CREDENTIALS.user)
    monkeypatch.setenv("FDA_DASHBOARD_KEY", CREDENTIALS.key)
    site.respond("/v1/inspections_citations", _reply(
        [_row(9001, 3000000001, 2027, "21 CFR 211.192", "2025-03-14"),
         _row(9002, 3000000001, 2027, "21 CFR 211.192", "2023-05-02"),
         _row(7001, 3000000009, 99, "21 CFR 117.35", "2022-02-02", ProgramArea="Foods")],
        total=3))  # fmt: skip
    client, _ = make_client()
    out = tmp_path / "citations.jsonl"
    args = ["citations", "--country", "India", "--since", "2021-01-01", "--program-area", "Drugs"]
    args += ["--api-url", site.base_url + "/v1/inspections_citations", "--out", str(out)]

    assert main(args, client) == 0

    rows = list(read_jsonl(out))
    assert [row["inspection_id"] for row in rows] == ["9001", "9002"]  # the Foods row is dropped
    sent = json.loads(site.posts[0][2])
    assert sent["filters"] == {"CountryName": ["India"], "InspectionEndDateFrom": ["2021-01-01"]}
    printed = capsys.readouterr().out
    assert "wrote 2 citations from 2 inspections at 1 plants" in printed
    assert "211.192 (2)" in printed
    assert CREDENTIALS.key not in printed
    meta = json.loads(out.with_suffix(".meta.json").read_text())
    assert meta["scope"].startswith(
        "Form 483 citations from FDA's Data Dashboard, Drugs program area, inspections in India "
        "ending 2023-05-02 to 2025-03-14, retrieved "
    )
    assert (meta["fda_total"], meta["citations"], meta["inspections"], meta["plants"]) == (
        3,
        2,
        2,
        1,
    )
    assert meta["caveat"].startswith("Not all inspections")


def test_command_hides_credentials_that_fda_echoes_back(site, make_client, monkeypatch, capsys):
    monkeypatch.setenv("FDA_DASHBOARD_USER", CREDENTIALS.user)
    monkeypatch.setenv("FDA_DASHBOARD_KEY", CREDENTIALS.key)
    echo = {"statuscode": 401, "message": f"Not Authorized: {CREDENTIALS.user} {CREDENTIALS.key}"}
    site.respond("/v1/inspections_citations", json.dumps(echo), content_type="application/json")
    client, _ = make_client()
    args = ["citations", "--fei", "3000000001"]

    assert main([*args, "--api-url", site.base_url + "/v1/inspections_citations"], client) == 1

    err = capsys.readouterr().err
    assert "Not Authorized" in err
    assert CREDENTIALS.user not in err and CREDENTIALS.key not in err


def test_refresh_asks_fda_again(site, make_client):
    site.respond("/v1/inspections_citations", _reply([], code=412))
    client, _ = make_client()
    url = site.base_url + "/v1/inspections_citations"

    fetch_citations(client, CREDENTIALS, {"FEINumber": [1]}, url=url)
    fetch_citations(client, CREDENTIALS, {"FEINumber": [1]}, url=url)
    assert len(site.posts) == 1
    fetch_citations(client, CREDENTIALS, {"FEINumber": [1]}, url=url, refresh=True)
    assert len(site.posts) == 2
