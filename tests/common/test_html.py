from conftest import FIXTURES

from p192.common.html import html_to_text, parse_cell_html, parse_tables


def test_text_comes_from_the_article_not_menus_scripts_or_footer():
    text = html_to_text((FIXTURES / "synthetic" / "letter.html").read_text())

    assert "Sangareddy District, Telangana 502325\nIndia" in text
    assert "(21 CFR 211.192)" in text
    assert "window.trackers" not in text
    assert "Home" not in text
    assert "Content current as of" not in text


def test_text_falls_back_to_whole_page_without_a_main_region():
    assert html_to_text("<div><p>short page</p><script>x()</script></div>") == "short page"


def test_tables_keep_headers_links_and_dates():
    tables = parse_tables((FIXTURES / "synthetic" / "listing.html").read_text())

    assert len(tables) == 1
    table = tables[0]
    assert table.headers[:3] == ["Posted Date", "Letter Issue Date", "Company Name"]
    assert len(table.rows) == 3
    first = table.rows[0]
    assert first[1].datetimes == ["2026-10-01T12:00:00Z"]
    assert first[2].text == "Example Pharma Private Limited"
    assert first[2].links[0].endswith("example-pharma-private-limited-999999-10012026")


def test_single_cell_fragment():
    cell = parse_cell_html('<a href="/x">Acme <b>Ltd</b></a>')
    assert (cell.text, cell.links) == ("Acme Ltd", ["/x"])

    date = parse_cell_html('<time datetime="2026-10-01T12:00:00Z">10/01/2026</time>')
    assert (date.text, date.datetimes) == ("10/01/2026", ["2026-10-01T12:00:00Z"])
