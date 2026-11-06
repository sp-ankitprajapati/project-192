"""FDA's Inspection Observations files, tested on the real FY2025 file and page (saved by atlas
run 42204150508). Expected values were read from the spreadsheet itself."""

import json

import pytest
from conftest import FIXTURES, make_xlsx, xlsx_row

from p192.atlas.__main__ import main
from p192.atlas.observations import (
    ObservationFormatError,
    observation_file_links,
    parse_observation_year,
)
from p192.common.xlsx import read_xlsx

SAVED = FIXTURES / "fda" / "observations"
FY2025_FILE = SAVED / "inspection-observations-fy2025.xlsx"
FY2025_URL = "https://www.fda.gov/media/190190/download?attachment"
REDPEN_BASELINE = FIXTURES.parent.parent / "src" / "p192" / "redpen" / "form483.json"


@pytest.fixture(scope="module")
def fy2025():
    return parse_observation_year(read_xlsx(FY2025_FILE), 2025)


def test_real_fy2025_drugs_tab_totals(fy2025):
    assert fy2025.inspections_window == "10/1/2024 to 9/30/2025"
    assert fy2025.form_483s_issued == 713
    assert len(fy2025.observations) == 316
    assert fy2025.times_cited == 2837
    top = fy2025.observations[0]
    assert (top.cite_id, top.reference, top.frequency, top.rank) == (
        "1105",
        "21 CFR 211.22(d)",
        243,
        1,
    )
    assert top.short_description == "Procedures not in writing, fully followed"  # spaces squeezed


def test_real_fy2025_investigation_observations(fy2025):
    found = [(o.cite_id, o.frequency, o.rank) for o in fy2025.for_section("211.192")]

    assert found == [("2027", 164, 2), ("4402", 32, 16), ("4576", 22, 29), ("2026", 9, 63),
                     ("2028", 9, 63)]  # fmt: skip
    extent = fy2025.by_cite_id("2028")
    assert extent.short_description == "Extent of discrepancy, failure investigations"
    assert "did not extend to [other batches of the same drug product]" in extent.long_description
    incomplete = fy2025.by_cite_id("4402")
    assert "do not [always] include the conclusions and follow-up" in incomplete.long_description


def test_act_references_have_no_cfr_section(fy2025):
    act = [o for o in fy2025.observations if o.reference.startswith("FDCA")]

    assert act
    assert all(o.section is None for o in act)
    assert any(o.reference == "FDCA 501(a)(2)(A)" for o in act)


def test_real_page_links_every_year():
    links = observation_file_links((SAVED / "inspection-observations.html").read_text("utf-8"))

    assert sorted(links) == list(range(2006, 2026))
    assert links[2025] == FY2025_URL
    assert links[2024] == "https://www.fda.gov/media/185090/download?attachment"  # absolute href
    assert links[2006] == "https://www.fda.gov/media/80720/download"


def test_older_summary_layout_is_read_too(tmp_path):
    # FY2021-FY2023 files put the same summary several columns to the right
    path = tmp_path / "fy2023.xlsx"
    summary = "".join(
        [
            xlsx_row(1, {"B": "Number of 483 issued from the System*"}),
            xlsx_row(2, {"D": "Inspections ending between 10/1/2022 and 9/30/2023"}),
            xlsx_row(3, {"E": "Cite Program Area", "F": "FDA-483s Issued"}),
            xlsx_row(4, {"E": "Drugs", "F": "510"}),
        ]
    )
    header = {"A": "Citation Program Area", "B": "Cite Id", "C": "Reference Number",
              "D": "Short Description", "E": "Long Description", "F": "Frequency"}  # fmt: skip
    drugs = xlsx_row(1, header) + xlsx_row(
        2, {"A": "Drugs", "B": "2027", "C": "21 CFR 211.192", "D": "x", "E": "y", "F": "114"}
    )
    make_xlsx(path, {"Summary": summary, "Drugs": drugs})

    year = parse_observation_year(read_xlsx(path), 2023)

    assert (year.inspections_window, year.form_483s_issued) == ("10/1/2022 to 9/30/2023", 510)
    assert year.observations[0].section == "211.192"


def test_a_missing_tab_is_an_error(tmp_path):
    path = tmp_path / "other.xlsx"
    make_xlsx(path, {"Devices": xlsx_row(1, {"A": "Frequency"})})

    with pytest.raises(ObservationFormatError):
        parse_observation_year(read_xlsx(path), 2025)


def test_command_prints_the_year_and_rebuilds_red_pens_baseline(tmp_path, make_client, capsys):
    client, _ = make_client()  # never used: the command reads a saved file only
    out = tmp_path / "form483.json"
    args = ["observations", "--file", str(FY2025_FILE), "--fiscal-year", "2025"]
    args += ["--section", "211.192", "--file-url", FY2025_URL, "--redpen-out", str(out)]

    assert main(args, client) == 0

    printed = capsys.readouterr().out
    assert "316 observation types cited 2,837 times on 713 Form 483s" in printed
    assert '#2 cite 2027 "Investigations of discrepancies, failures": 164' in printed
    # the committed file is exactly what the command writes from the saved FY2025 file
    assert out.read_text("utf-8") == REDPEN_BASELINE.read_text("utf-8")
    assert json.loads(out.read_text("utf-8"))["source"]["file"] == FY2025_URL
    assert client.network_requests == 0


def test_command_reports_an_unexpected_layout_without_a_traceback(tmp_path, make_client, capsys):
    path = tmp_path / "other.xlsx"
    make_xlsx(path, {"Devices": xlsx_row(1, {"A": "Frequency"})})
    client, _ = make_client()

    assert main(["observations", "--file", str(path), "--fiscal-year", "2025"], client) == 1
    assert "no 'Drugs' tab" in capsys.readouterr().err
