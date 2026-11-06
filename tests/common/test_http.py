import pytest
from conftest import FIXTURES

from p192.common.http import BlockedError, FetchError, RobotsDisallowedError, _retry_delay


def test_fetches_once_then_serves_from_cache(site, make_client):
    site.respond("/page", "<p>hello</p>")
    client, _ = make_client()

    first = client.get(site.base_url + "/page")
    second = client.get(site.base_url + "/page")

    assert first.text() == "<p>hello</p>"
    assert not first.from_cache
    assert second.from_cache
    assert second.body == first.body
    assert site.hits["/page"] == 1


def test_cache_survives_a_new_client(site, make_client):
    site.respond("/page", "cached body")
    client, _ = make_client()
    client.get(site.base_url + "/page")

    fresh, _ = make_client()

    assert fresh.get(site.base_url + "/page").from_cache
    assert site.hits["/page"] == 1


def test_default_user_agent_is_the_honest_library_default(site, make_client):
    site.respond("/page", "x")
    client, _ = make_client()
    client.get(site.base_url + "/page")

    assert site.user_agents
    assert all(ua.startswith("Python-urllib/") for ua in site.user_agents)
    assert client.agent_name.startswith("Python-urllib/")


def test_custom_user_agent_is_sent_and_used_for_robots(site, make_client):
    site.respond("/robots.txt", "User-agent: tester\nDisallow: /\n", content_type="text/plain")
    site.respond("/page", "x")
    client, _ = make_client(user_agent="tester/1.0")

    with pytest.raises(RobotsDisallowedError):
        client.get(site.base_url + "/page")
    assert site.user_agents == ["tester/1.0"]


def test_block_page_redirect_stops_without_retrying(site, make_client):
    site.respond("/page", status=302, headers={"Location": "/apology_objects/abuse.html"})
    client, sleeps = make_client()

    with pytest.raises(BlockedError):
        client.get(site.base_url + "/page")

    assert site.hits["/page"] == 1
    assert sleeps == []
    assert client.cached(site.base_url + "/page") is None


def test_block_page_served_with_200_also_stops(site, make_client):
    site.respond("/page", status=302, headers={"Location": "/apology_objects/sorry.html"})
    site.respond("/apology_objects/sorry.html", "<title>FDA Apology</title>")
    client, _ = make_client()

    with pytest.raises(BlockedError):
        client.get(site.base_url + "/page")


def test_block_page_without_a_redirect_also_stops(site, make_client):
    # the shape fda.gov served on 2026-11-06, minus the Location header
    page = (
        '<html><head><title>FDA Apology</title><noscript><meta http-equiv="refresh" '
        'content="0; url=/apology_objects/abuse-detection-apology.html"></noscript></head></html>'
    )
    site.respond("/page", page, status=302)
    client, sleeps = make_client()

    with pytest.raises(BlockedError):
        client.get(site.base_url + "/page")
    assert site.hits["/page"] == 1
    assert sleeps == []


def test_respects_robots_disallow(site, make_client):
    site.respond("/robots.txt", "User-agent: *\nDisallow: /private\n", content_type="text/plain")
    site.respond("/private/doc", "secret")
    site.respond("/public", "open")
    client, _ = make_client()

    with pytest.raises(RobotsDisallowedError):
        client.get(site.base_url + "/private/doc")
    assert client.get(site.base_url + "/public").body == b"open"

    assert site.hits["/private/doc"] == 0
    assert site.hits["/robots.txt"] == 1


def test_forbidden_robots_file_disallows_everything(site, make_client):
    site.respond("/robots.txt", "no", status=403, content_type="text/plain")
    site.respond("/page", "x")
    client, _ = make_client()

    with pytest.raises(RobotsDisallowedError):
        client.get(site.base_url + "/page")
    assert site.hits["/page"] == 0


def test_missing_robots_file_allows_everything(site, make_client):
    site.respond("/page", "x")
    client, _ = make_client()

    assert client.get(site.base_url + "/page").body == b"x"
    assert site.hits["/robots.txt"] == 1


def test_retries_busy_server_and_honours_retry_after(site, make_client):
    site.respond("/flaky", "busy", status=503, headers={"Retry-After": "7"})
    site.respond("/flaky", "ok")
    client, sleeps = make_client()

    assert client.get(site.base_url + "/flaky").body == b"ok"
    assert site.hits["/flaky"] == 2
    assert 7.0 in sleeps


def test_not_found_raises_and_is_not_cached(site, make_client):
    client, _ = make_client()

    with pytest.raises(FetchError) as info:
        client.get(site.base_url + "/missing")

    assert info.value.status == 404
    assert client.cached(site.base_url + "/missing") is None


def test_waits_between_network_requests(site, make_client):
    site.respond("/a", "a")
    site.respond("/b", "b")
    client, sleeps = make_client(min_interval_s=2.0, clock=lambda: 100.0)

    client.get(site.base_url + "/a")
    client.get(site.base_url + "/b")

    # robots.txt, then /a, then /b: the second and third requests each wait the full interval
    assert sleeps.count(2.0) == 2
    assert client.network_requests == 3


def test_honours_robots_crawl_delay_when_longer_than_our_interval(site, make_client):
    site.respond("/robots.txt", "User-agent: *\nCrawl-delay: 5\n", content_type="text/plain")
    site.respond("/a", "a")
    site.respond("/b", "b")
    client, sleeps = make_client(min_interval_s=2.0, clock=lambda: 100.0)

    client.get(site.base_url + "/a")
    client.get(site.base_url + "/b")

    assert sleeps.count(5.0) == 2
    assert 2.0 not in sleeps


def test_fdas_real_robots_file_spaces_requests_30_seconds_apart(site, make_client):
    # FDA's robots.txt (2026-11-06) asks every other crawler for "Crawl-Delay: 30".
    robots = (FIXTURES / "fda" / "robots.txt").read_text(encoding="utf-8")
    site.respond("/robots.txt", robots, content_type="text/plain")
    site.respond("/a", "a")
    site.respond("/b", "b")
    client, sleeps = make_client(min_interval_s=5.0, clock=lambda: 100.0)

    client.get(site.base_url + "/a")
    client.get(site.base_url + "/b")

    assert sleeps.count(30.0) == 2
    with pytest.raises(RobotsDisallowedError):
        client.get(site.base_url + "/node/360089")


@pytest.mark.parametrize(
    ("retry_after", "attempt", "expected"),
    [("10", 0, 10.0), ("999", 0, 120.0), (None, 0, 5.0), (None, 2, 20.0), ("soon", 1, 10.0)],
)
def test_retry_delay(retry_after, attempt, expected):
    assert _retry_delay(retry_after, attempt) == expected


def test_post_json_sends_headers_caches_by_body_and_never_stores_credentials(site, make_client):
    site.respond("/api", '{"ok": 1}', content_type="application/json")
    client, _ = make_client()
    secret = {"Authorization-Key": "s3cret-key"}

    first = client.post_json(site.base_url + "/api", {"q": 1}, secret)
    again = client.post_json(site.base_url + "/api", {"q": 1}, secret)
    other = client.post_json(site.base_url + "/api", {"q": 2}, secret)

    assert first.body == b'{"ok": 1}' and again.from_cache and not other.from_cache
    assert len(site.posts) == 2  # the repeated query came from the cache
    path, headers, body = site.posts[0]
    assert (path, body) == ("/api", b'{"q":1}')
    assert headers["Authorization-Key"] == "s3cret-key"
    assert headers["Content-Type"] == "application/json"
    stored = b"".join(p.read_bytes() for p in client.cache_dir.rglob("*") if p.is_file())
    assert b"s3cret-key" not in stored


def test_post_json_does_not_cache_a_reply_the_check_rejects(site, make_client):
    site.respond("/api", '{"statuscode": 401}', content_type="application/json")
    client, _ = make_client()

    def reject(response):
        raise ValueError("refused")

    for _ in range(2):
        with pytest.raises(ValueError):
            client.post_json(site.base_url + "/api", {"q": 1}, check=reject)
    assert len(site.posts) == 2  # asked again: nothing was cached


def test_refresh_fetches_again_and_replaces_the_cached_copy(site, make_client):
    site.respond("/listing", "week 1")
    site.respond("/listing", "week 2")
    client, _ = make_client()

    assert client.get(site.base_url + "/listing").text() == "week 1"
    assert client.get(site.base_url + "/listing").text() == "week 1"  # cached
    assert client.get(site.base_url + "/listing", refresh=True).text() == "week 2"
    assert client.get(site.base_url + "/listing").text() == "week 2"  # the new copy is kept
    assert site.hits["/listing"] == 2


def test_remember_puts_a_saved_page_in_the_cache(make_client):
    client, _ = make_client()

    client.remember("https://example.org/letter", b"<p>saved</p>", "text/html", "2026-11-06")

    cached = client.cached("https://example.org/letter")
    assert (cached.body, cached.fetched_at) == (b"<p>saved</p>", "2026-11-06")
    assert client.get("https://example.org/letter").from_cache
    assert client.network_requests == 0
