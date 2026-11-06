"""Shared test helpers: fixture paths, a local fake web site, a client wired to it, and a
minimal .xlsx writer."""

from __future__ import annotations

import http.server
import threading
import urllib.request
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from p192.common.http import PoliteClient

FIXTURES = Path(__file__).parent / "fixtures"

_XLSX_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_XLSX_REL_NS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_XLSX_PKG_NS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'


def make_xlsx(path: Path, sheets: dict[str, str], shared: list[str] | None = None) -> None:
    """Write a minimal .xlsx: `sheets` maps each sheet name to its <sheetData> body. The
    second sheet's part is linked by an absolute path, as some writers do."""
    entries = "".join(
        f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(sheets, 1)
    )
    rels = "".join(
        f'<Relationship Id="rId{i}" Target="{"/xl/" if i == 2 else ""}worksheets/sheet{i}.xml" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
        for i in range(1, len(sheets) + 1)
    )
    workbook = f"<workbook {_XLSX_NS} {_XLSX_REL_NS}><sheets>{entries}</sheets></workbook>"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr(
            "xl/_rels/workbook.xml.rels", f"<Relationships {_XLSX_PKG_NS}>{rels}</Relationships>"
        )
        for i, body in enumerate(sheets.values(), 1):
            archive.writestr(
                f"xl/worksheets/sheet{i}.xml",
                f"<worksheet {_XLSX_NS}><sheetData>{body}</sheetData></worksheet>",
            )
        if shared is not None:
            archive.writestr("xl/sharedStrings.xml", f"<sst {_XLSX_NS}>{''.join(shared)}</sst>")


def xlsx_row(number: int, cells: dict[str, str]) -> str:
    """One <row> of inline-string cells, e.g. xlsx_row(2, {"A": "Drugs", "C": "713"})."""
    body = "".join(
        f'<c r="{col}{number}" t="inlineStr"><is><t>{text}</t></is></c>'
        for col, text in cells.items()
    )
    return f'<row r="{number}">{body}</row>'


@dataclass
class _Route:
    status: int
    body: bytes
    content_type: str
    headers: dict[str, str]


@dataclass
class FakeSite:
    """A local HTTP server. Each path serves its queued responses in order; the last repeats.

    `hits` counts requests by full path including the query string.
    """

    base_url: str = ""
    routes: dict[str, list[_Route]] = field(default_factory=dict)
    hits: Counter[str] = field(default_factory=Counter)
    user_agents: list[str] = field(default_factory=list)
    # POST requests received: path, headers, body
    posts: list[tuple[str, dict[str, str], bytes]] = field(default_factory=list)

    def respond(
        self,
        path: str,
        body: bytes | str = b"",
        status: int = 200,
        content_type: str = "text/html; charset=utf-8",
        headers: dict[str, str] | None = None,
    ) -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.routes.setdefault(path, []).append(_Route(status, data, content_type, headers or {}))


@pytest.fixture
def site() -> Iterator[FakeSite]:
    state = FakeSite()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 (name required by BaseHTTPRequestHandler)
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            state.posts.append((self.path, dict(self.headers.items()), body))
            self.do_GET()

        def do_GET(self) -> None:  # noqa: N802 (name required by BaseHTTPRequestHandler)
            state.hits[self.path] += 1
            state.user_agents.append(self.headers.get("User-Agent", ""))
            # an exact path-and-query route wins; otherwise a route for the bare path answers
            queue = state.routes.get(self.path) or state.routes.get(self.path.split("?", 1)[0])
            if not queue:
                route = _Route(404, b"not found", "text/plain", {})
            else:
                route = queue.pop(0) if len(queue) > 1 else queue[0]
            self.send_response(route.status)
            self.send_header("Content-Type", route.content_type)
            for name, value in route.headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(route.body)))
            self.end_headers()
            self.wfile.write(route.body)

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state.base_url = f"http://127.0.0.1:{server.server_address[1]}"
    yield state
    server.shutdown()
    server.server_close()


@pytest.fixture
def make_client(tmp_path: Path) -> Callable[..., tuple[PoliteClient, list[float]]]:
    """Build a client that skips real waiting and ignores proxy settings from the environment."""

    def factory(**kwargs: object) -> tuple[PoliteClient, list[float]]:
        sleeps: list[float] = []
        kwargs.setdefault("cache_dir", tmp_path / "cache")
        kwargs.setdefault("min_interval_s", 0.0)
        kwargs.setdefault("sleep", sleeps.append)
        kwargs.setdefault("opener", urllib.request.build_opener(urllib.request.ProxyHandler({})))
        return PoliteClient(**kwargs), sleeps  # type: ignore[arg-type]

    return factory
