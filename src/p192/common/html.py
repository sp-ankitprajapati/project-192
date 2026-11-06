"""Turn HTML pages into plain text and tables, using only the standard library."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
)
_SKIP = frozenset(
    {"script", "style", "noscript", "template", "svg", "nav", "footer", "form", "button"}
)
_BLOCK = frozenset(
    {
        "address", "article", "blockquote", "br", "dd", "div", "dl", "dt", "h1", "h2", "h3",
        "h4", "h5", "h6", "hr", "li", "main", "ol", "p", "pre", "section", "table", "td",
        "th", "tr", "ul",
    }
)  # fmt: skip
# Below this many characters, a "main content" region is probably a stub; use the whole page.
_MIN_MAIN_CHARS = 200


def _is_main_region(tag: str, attrs: dict[str, str]) -> bool:
    return (
        tag in ("article", "main")
        or attrs.get("role") == "main"
        or attrs.get("id") in ("main-content", "main")
    )


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool]] = []
        self.skip_depth = 0
        self.pre_depth = 0
        self.all_parts: list[str] = []
        self.main_parts: list[str] = []

    @property
    def in_main(self) -> bool:
        return any(is_main for _, is_main in self.stack)

    def _emit(self, text: str) -> None:
        if self.skip_depth:
            return
        self.all_parts.append(text)
        if self.in_main:
            self.main_parts.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self.skip_depth += 1
        if tag == "pre":
            self.pre_depth += 1
        if tag in _BLOCK:
            self._emit("\n")
        if tag not in _VOID:
            attr_map = {k: v or "" for k, v in attrs}
            self.stack.append((tag, _is_main_region(tag, attr_map)))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK:
            self._emit("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCK:
            self._emit("\n")
        if tag in _SKIP and self.skip_depth:
            self.skip_depth -= 1
        if tag == "pre" and self.pre_depth:
            self.pre_depth -= 1
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data: str) -> None:
        # Like a browser: newlines in the page source are just spaces, except inside <pre>.
        self._emit(data if self.pre_depth else data.replace("\n", " "))


def _tidy(text: str) -> str:
    lines = [re.sub(r"[ \t\r\f\v ]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def html_to_text(html: str) -> str:
    """Readable text of a page, preferring its main content region over menus and footers."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    main = _tidy("".join(parser.main_parts))
    return main if len(main) >= _MIN_MAIN_CHARS else _tidy("".join(parser.all_parts))


@dataclass
class Cell:
    text: str = ""
    links: list[str] = field(default_factory=list)
    datetimes: list[str] = field(default_factory=list)
    is_header: bool = False


@dataclass
class Table:
    headers: list[str] = field(default_factory=list)
    rows: list[list[Cell]] = field(default_factory=list)


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[Table] = []
        self.row: list[Cell] | None = None
        self.cell: Cell | None = None
        self.cell_text: list[str] = []
        self.loose = Cell()  # collects content outside any table (used for single cells)
        self.loose_text: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: v or "" for k, v in attrs}
        if tag in ("script", "style"):
            self.skip_depth += 1
        elif tag == "table":
            self.tables.append(Table())
        elif tag == "tr" and self.tables:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = Cell(is_header=tag == "th")
            self.cell_text = []
        target = self.cell if self.cell is not None else self.loose
        if tag == "a" and attr_map.get("href"):
            target.links.append(attr_map["href"])
        elif tag == "time" and attr_map.get("datetime"):
            target.datetimes.append(attr_map["datetime"])
        elif tag == "br":
            self._text(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self.skip_depth:
            self.skip_depth -= 1
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.cell.text = _tidy(" ".join(self.cell_text)).replace("\n", " ")
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None and self.tables:
            table = self.tables[-1]
            if self.row and all(c.is_header for c in self.row) and not table.headers:
                table.headers = [c.text for c in self.row]
            elif self.row:
                table.rows.append(self.row)
            self.row = None

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self._text(data)

    def _text(self, data: str) -> None:
        if self.cell is not None:
            self.cell_text.append(data)
        else:
            self.loose_text.append(data)


def parse_tables(html: str) -> list[Table]:
    """Every <table> in the page, with header names and cell text, links and <time> values."""
    parser = _TableParser()
    parser.feed(html)
    parser.close()
    return parser.tables


def parse_cell_html(fragment: str) -> Cell:
    """Parse one table cell given as an HTML fragment (as JSON table APIs often return)."""
    parser = _TableParser()
    parser.feed(fragment)
    parser.close()
    cell = parser.loose
    cell.text = _tidy(" ".join(parser.loose_text)).replace("\n", " ")
    return cell
