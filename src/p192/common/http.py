"""Polite HTTP fetching with an on-disk cache.

Project rules (CLAUDE.md): an honest, generic user agent, respect robots.txt, pause between
requests, never fetch the same URL twice, and stop at the first bot-detection page instead of
retrying. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

# None sends the HTTP library's own default ("Python-urllib/3.x"): honest about what we are and
# generic. fda.gov's bot protection redirected a custom research name to a block page (2026-11-06).
USER_AGENT: str | None = None
DEFAULT_CACHE_DIR = Path("data/raw/http_cache")
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_DELAY_S = 120.0
# Fragments of block-page URLs; landing on one, or getting a page that points to one, ends the
# run. fda.gov's bot protection (Akamai) sends blocked clients to "apology" pages.
BLOCK_PAGE_MARKERS = ("/apology_objects/",)
BLOCK_SNIFF_BYTES = 4096  # a block page names its target near the top (meta refresh or script)


class RobotsDisallowedError(Exception):
    """robots.txt for the host does not allow this URL for our user agent."""


class FetchError(Exception):
    """The URL could not be fetched: a non-200 status, or a network failure after retries."""

    def __init__(self, url: str, status: int | None, reason: str) -> None:
        detail = f" (HTTP {status})" if status is not None else ""
        super().__init__(f"{url}: {reason}{detail}")
        self.url = url
        self.status = status
        self.reason = reason


class BlockedError(FetchError):
    """The site's bot protection sent us to a block page. Stop; do not retry or work around it."""


def _block_page(final_url: str, body: bytes = b"") -> bool:
    """True when we were sent to a block page, or the reply itself is one."""
    head = body[:BLOCK_SNIFF_BYTES].decode("utf-8", errors="replace")
    return any(marker in final_url or marker in head for marker in BLOCK_PAGE_MARKERS)


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    content_type: str
    fetched_at: str
    body: bytes
    from_cache: bool

    def text(self) -> str:
        charset = "utf-8"
        if "charset=" in self.content_type:
            charset = self.content_type.split("charset=", 1)[1].split(";", 1)[0].strip()
        try:
            return self.body.decode(charset or "utf-8", errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


def cache_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


@dataclass
class PoliteClient:
    """Fetches URLs at most once, slowly, and only where robots.txt allows."""

    cache_dir: Path = DEFAULT_CACHE_DIR
    min_interval_s: float = 2.0
    timeout_s: float = 30.0
    max_retries: int = 3
    user_agent: str | None = USER_AGENT
    opener: urllib.request.OpenerDirector | None = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    network_requests: int = field(default=0, init=False)
    _robots: dict[str, urllib.robotparser.RobotFileParser] = field(
        default_factory=dict, init=False, repr=False
    )
    _crawl_delay: dict[str, float] = field(default_factory=dict, init=False, repr=False)
    _last_request: float | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self.cache_dir = Path(self.cache_dir)
        if self.opener is None:
            self.opener = urllib.request.build_opener()

    @property
    def agent_name(self) -> str:
        """The user agent actually sent, which is also the name robots.txt rules are matched on."""
        if self.user_agent:
            return self.user_agent
        defaults = {name.lower(): value for name, value in self.opener.addheaders}
        return defaults.get("user-agent", "Python-urllib")

    def get(self, url: str, refresh: bool = False) -> Response:
        """Return `url`'s body, from the cache when we have fetched it before.

        `refresh` fetches again and replaces the cached copy: only for pages whose content is
        expected to change, such as a listing checked for new letters.
        """
        cached = None if refresh else self.cached(url)
        if cached is not None:
            return cached
        self.check_robots(url)
        status, content_type, body = self._fetch(url)
        if status != 200:
            raise FetchError(url, status, "unexpected status")
        response = Response(url, status, content_type, _now(), body, from_cache=False)
        self._write_cache(response)
        return response

    def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
        check: Callable[[Response], None] | None = None,
        refresh: bool = False,
    ) -> Response:
        """POST a JSON query; from the cache when the same query was sent before.

        The cache key is the URL plus a hash of the body. `headers` (credentials, for example) are
        sent but never cached or logged. `check` sees the reply first and may raise; a reply it
        rejects is not cached, so a fixed request is retried on the next run. `refresh` asks
        again and replaces the cached reply, for queries whose answer changes over time.
        """
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        key = f"{url}#POST:{hashlib.sha256(body).hexdigest()}"
        cached = None if refresh else self.cached(key)
        if cached is not None:
            return cached
        self.check_robots(url)
        sent = {"Content-Type": "application/json", **(headers or {})}
        status, content_type, data = self._fetch(url, body, sent)
        response = Response(key, status, content_type, _now(), data, from_cache=False)
        if check is not None:
            check(response)
        if status != 200:
            raise FetchError(url, status, "unexpected status")
        self._write_cache(response)
        return response

    def remember(self, url: str, body: bytes, content_type: str, fetched_at: str) -> None:
        """Put a page fetched earlier (and saved elsewhere) into the cache, so it is not fetched
        again. Status 200 only; the caller vouches for where the copy came from."""
        self._write_cache(Response(url, 200, content_type, fetched_at, body, from_cache=False))

    def cached(self, url: str) -> Response | None:
        body_path, meta_path = self.cache_paths(url)
        if not (body_path.exists() and meta_path.exists()):
            return None
        meta = json.loads(meta_path.read_text("utf-8"))
        return Response(
            url=url,
            status=meta["status"],
            content_type=meta["content_type"],
            fetched_at=meta["fetched_at"],
            body=body_path.read_bytes(),
            from_cache=True,
        )

    def cache_paths(self, url: str) -> tuple[Path, Path]:
        key = cache_key(url)
        folder = self.cache_dir / key[:2]
        return folder / f"{key}.body", folder / f"{key}.json"

    def check_robots(self, url: str) -> None:
        origin = _origin(url)
        parser = self._robots.get(origin)
        if parser is None:
            parser = self._load_robots(origin)
            self._robots[origin] = parser
        if not parser.can_fetch(self.agent_name, url):
            raise RobotsDisallowedError(f"robots.txt disallows {url}")

    def _load_robots(self, origin: str) -> urllib.robotparser.RobotFileParser:
        robots_url = f"{origin}/robots.txt"
        parser = urllib.robotparser.RobotFileParser(robots_url)
        status, _, body = self._fetch(robots_url)
        if status == 200:
            parser.parse(body.decode("utf-8", errors="replace").splitlines())
            delay = parser.crawl_delay(self.agent_name)
            if delay:
                self._crawl_delay[origin] = float(delay)
        elif status in (401, 403):
            parser.disallow_all = True
        elif 400 <= status < 500:
            parser.allow_all = True
        else:
            raise FetchError(robots_url, status, "cannot read robots.txt")
        return parser

    def _fetch(
        self, url: str, body: bytes | None = None, extra_headers: dict[str, str] | None = None
    ) -> tuple[int, str, bytes]:
        attempt = 0
        while True:
            self._wait_turn(url)
            headers = {"User-Agent": self.user_agent} if self.user_agent else {}
            headers.update(extra_headers or {})
            method = "GET" if body is None else "POST"
            request = urllib.request.Request(url, data=body, headers=headers, method=method)
            self.network_requests += 1
            try:
                with self.opener.open(request, timeout=self.timeout_s) as resp:
                    body = resp.read()
                    if _block_page(resp.geturl(), body):
                        raise BlockedError(url, resp.status, f"got a block page at {resp.geturl()}")
                    return resp.status, resp.headers.get("Content-Type", ""), body
            except urllib.error.HTTPError as err:
                final_url = getattr(err, "filename", None) or ""
                body = err.read()
                if _block_page(final_url, body):
                    raise BlockedError(url, err.code, f"got a block page at {final_url}") from err
                if err.code in RETRY_STATUSES and attempt < self.max_retries:
                    self.sleep(_retry_delay(err.headers.get("Retry-After"), attempt))
                    attempt += 1
                    continue
                content_type = err.headers.get("Content-Type", "") if err.headers else ""
                return err.code, content_type, body
            except (urllib.error.URLError, TimeoutError) as err:
                if attempt < self.max_retries:
                    self.sleep(_retry_delay(None, attempt))
                    attempt += 1
                    continue
                raise FetchError(url, None, f"network error: {err}") from err

    def _wait_turn(self, url: str) -> None:
        """Pause so requests are spaced by our interval, or the site's Crawl-delay if longer."""
        interval = max(self.min_interval_s, self._crawl_delay.get(_origin(url), 0.0))
        if self._last_request is not None:
            wait = interval - (self.clock() - self._last_request)
            if wait > 0:
                self.sleep(wait)
        self._last_request = self.clock()

    def _write_cache(self, response: Response) -> None:
        body_path, meta_path = self.cache_paths(response.url)
        body_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(body_path, response.body)
        meta = {
            "url": response.url,
            "status": response.status,
            "content_type": response.content_type,
            "fetched_at": response.fetched_at,
        }
        _atomic_write(meta_path, json.dumps(meta, indent=2).encode("utf-8"))


def _retry_delay(retry_after: str | None, attempt: int) -> float:
    if retry_after:
        try:
            return min(float(retry_after), MAX_RETRY_DELAY_S)
        except ValueError:
            try:
                when = parsedate_to_datetime(retry_after)
                return min(max((when - datetime.now(UTC)).total_seconds(), 0.0), MAX_RETRY_DELAY_S)
            except (TypeError, ValueError):
                pass
    return min(5.0 * (2**attempt), MAX_RETRY_DELAY_S)


def _origin(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
