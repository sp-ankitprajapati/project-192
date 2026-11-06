# 0002: How we download from fda.gov

Date: 2026-11-06. Status: accepted.

## Decision

- FDA downloads run on GitHub Actions (`atlas-run` workflow), started by pushing a branch named
  `atlas/run-<n>`. The steps are the lines of `.github/atlas-run-commands.txt`; logs, real
  fixtures and derived tables are committed back to that branch.
- The client sends the HTTP library's own default user agent (`Python-urllib/3.x`). We never
  disguise it as a browser.
- We obey robots.txt, including FDA's `Crawl-Delay: 30`, so a run makes about two requests a
  minute. Every download is cached. GitHub lets a run reuse caches from its own branch and from
  main, so a cache built by a run on main serves every later branch.
- The first bot-protection page ends the run (exit code 3). We do not retry or work around it.
  Runs make no extra diagnostic requests; the atlas's own messages are the check.
- Warning-letter rows come from the listing page's own JSON endpoint, which the page describes
  in its settings, not from guessed URLs.

## Why

- Claude's cloud sessions cannot reach fda.gov; GitHub's runners can, and every run leaves a
  reviewable record in git.
- On 2026-11-06 FDA's bot protection blocked a custom research user agent but served the
  library default. An honest, generic name that respects the site's rules is the line we keep;
  a fake browser name would be working around the site's protection.
- Thirty seconds between requests is slow but what FDA asks for. Searching (for example
  `list --search India`) keeps runs short by fetching only the letters we need.

## Revisit when

- FDA offers an official bulk feed or API for warning letters with links to the letters.
- A run is blocked: stop, then look for an official channel (FDA's Data Dashboard API, or
  asking FDA) rather than changing how the client presents itself.
