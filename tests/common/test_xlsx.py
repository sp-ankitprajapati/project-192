import pytest
from conftest import make_xlsx

from p192.common.xlsx import XlsxError, column_index, read_xlsx


def test_reads_shared_inline_numeric_and_boolean_cells(tmp_path):
    path = tmp_path / "book.xlsx"
    shared = [
        "<si><t>Reference Number</t></si>",
        "<si><r><t>21 CFR </t></r><r><t>211.192</t></r><rPh><t>phonetic</t></rPh></si>",
    ]
    drugs = (
        '<row r="1"><c r="A1" t="s"><v>0</v></c>'
        '<c r="C1" t="inlineStr"><is><t>Frequency</t></is></c></row>'
        '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="C2"><v>312</v></c>'
        '<c r="D2" t="b"><v>1</v></c></row>'
    )
    make_xlsx(path, {"Drugs": drugs, "Devices": '<row r="1"><c r="B1"><v>7</v></c></row>'}, shared)

    sheets = read_xlsx(path)

    assert [sheet.name for sheet in sheets] == ["Drugs", "Devices"]
    assert sheets[0].rows == (
        ("Reference Number", "", "Frequency"),
        ("21 CFR 211.192", "", "312", "TRUE"),
    )
    assert sheets[1].rows == (("", "7"),)  # the second sheet's target is an absolute path


def test_nonempty_rows_skip_blank_rows(tmp_path):
    path = tmp_path / "book.xlsx"
    body = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t> </t></is></c></row>'
        '<row r="3"><c r="A3"><v>1</v></c></row>'
    )
    make_xlsx(path, {"Only": body})

    assert read_xlsx(path)[0].nonempty_rows() == [("1",)]


def test_a_page_that_is_not_a_workbook_is_refused(tmp_path):
    path = tmp_path / "page.xlsx"
    path.write_text("<html>an error page</html>")

    with pytest.raises(XlsxError):
        read_xlsx(path)


@pytest.mark.parametrize(("letters", "index"), [("A", 0), ("Z", 25), ("AA", 26), ("AZ", 51)])
def test_column_index(letters, index):
    assert column_index(letters) == index
