# 0006: Atlas data lives on the `atlas-data` branch and is refreshed weekly

Date: 2026-11-06. Status: accepted.

## Decision

- The atlas's tables and the letter pages they were built from are published to the `atlas-data`
  branch. It has its own history, is never merged into `main`, and holds public FDA data only.
- `.github/workflows/atlas-weekly.yml` runs on `main` every Wednesday at 04:17 UTC, and by hand
  from the Actions tab. It:
  1. puts the pages saved on `atlas-data` back into its HTTP cache (`seed-cache`);
  2. checks FDA's listing again (`list --search India --refresh`) and downloads only new letters;
  3. saves every letter page back to the branch (`save-fixtures`), then rebuilds the summary and
     the India site profiles;
  4. asks FDA's Data Dashboard for Form 483 citations (`citations --refresh`) when the owner's
     credentials are set (decision 0005), and adds them to the site profiles;
  5. commits the tables, pages and the run's log to `atlas-data`.
- Pages whose content is expected to change, such as the listing and the citations query, are
  fetched again each week on purpose. A letter page is downloaded once, ever.

## Why

- `data/` stays gitignored on `main`. A data branch keeps the tables in git, versioned and
  reviewable as weekly diffs, and any session can read them with `git show`, without a pull
  request every week.
- GitHub scopes Actions caches to a branch and removes caches unused for 7 days, so the cache
  alone cannot keep the "never download the same file twice" rule. The saved pages can.

## How to read it

```bash
git fetch origin atlas-data
git show origin/atlas-data:india/sites.jsonl | head
```

Decision 0003's precedents can be regenerated from here too: `--refs` reads
`india/warning_letters.jsonl` and `--pages` reads `india/letters/` (from a worktree of the branch).
The `--scope` then names that run's id and dates.

## Seeded

The branch was seeded on 2026-11-06 from atlas run 42180018472 (branch `atlas/run-5`): 55 letter
pages, their index, and the India tables.

## Limits

- "India" is FDA's full-text search, which matches word prefixes; each letter's country is then
  decided from its own text (CLAUDE.md domain notes).
- The branch grows by roughly 50 KB per new letter page.

## Revisit when

- Phase 0 widens beyond India, or the branch grows past a few hundred megabytes.
