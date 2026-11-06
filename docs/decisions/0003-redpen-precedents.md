# 0003: Red pen precedents live in a committed, generated file

Date: 2026-11-06. Status: accepted.

## Decision

- Red pen reads its FDA warning-letter precedents from two files committed in its package:
  - `src/p192/redpen/precedents.jsonl` holds one record per letter, violation and red pen
    check: the check id, the 21 CFR section heading the violation, the company, the plant's
    FEI, the MARCS-CMS number, the letter date, the letter URL, the violation number, and one
    sentence of FDA's findings, quoted verbatim.
  - `src/p192/redpen/precedents.meta.json` stores, once, the scope (what the letters are), the
    counts behind it, and the topic each check is matched on.
- Both files are written by `python -m p192.atlas precedents` in a stable order: by check,
  newest letter first, then URL and violation number. Nobody edits them by hand, so a change
  shows up in review as a diff of FDA's own sentences.
- The command reads listing rows and saved letter pages only, never fda.gov. If a drug CGMP
  letter in the listing rows has no saved page, it stops, because the counts would otherwise
  shrink without anyone noticing.
- Matching works on numbered violations headed by 21 CFR 211.192. It uses one fixed wording
  pattern per topic over FDA's findings: the text after the violation's heading and before
  "In response to this letter", where FDA's requests begin. Each match keeps the first matching
  sentence. RP004 and RP005 rest on ICH Q10, not 21 CFR 211.192, so they get no precedents in
  v1, and red pen says so.
- Red pen prints the scope next to every count it shows. The counts are lower bounds; red pen
  says that too.

## What the file holds now (atlas run 42180018472, branch `atlas/run-5`)

- Scope: "FDA warning letters to Indian drug plants found by FDA's search for 'India', May 2021
  to Oct 2026, atlas run 42180018472".
- 55 drug CGMP letters read. 54 concern plants in India, one letter per plant (FEI), dated
  2021-05-13 to 2026-10-27. For 52 of them the country comes from the plant's own address. For
  2 (Pritam International 2026, Eugia 2026) it comes from the recipient's address, so records
  show company and FEI, never a location.
- 16 of the 54 cite 21 CFR 211.192 in violation parentheses, the count in the run log. In 15
  it heads a numbered violation. Kenil Healthcare (2025) cites it only inside its quality-unit
  violation (headed 21 CFR 211.22), about record review before release. Red pen's counts
  therefore read "N of 15 letters that cite 21 CFR 211.192 as a numbered violation".
- 31 records from 14 letters: RP001 9 letters, RP002 5, RP003 3, RP006 4, RP007 10. The
  15th letter (Gopaldas Visram 2026, talc testing) matches no topic. Every match was read
  against its letter by hand, and every excerpt, FEI, MARCS-CMS number, company and date was
  checked against the run's own tables.

## How to regenerate

```bash
git fetch origin atlas/run-5
git worktree add ../atlas-run-5 FETCH_HEAD
uv run python -m p192.atlas precedents --section 211.192 --country India \
  --refs ../atlas-run-5/docs/runs/atlas-run-42180018472/warning_letters.jsonl \
  --pages ../atlas-run-5/tests/fixtures/fda/run \
  --scope "FDA warning letters to Indian drug plants found by FDA's search for 'India', May 2021 to Oct 2026, atlas run 42180018472"
git worktree remove ../atlas-run-5
uv run pytest -q
```

Then read the diff of `precedents.jsonl`: check every new or changed excerpt against its letter
before the pull request is merged. For a new run, `--scope` must name that run's search,
months and run id; the metadata's first and last letter dates show the months. The run must
also save its letter pages, one file per letter named after its URL, by adding a line such as
`save-fixtures --count 100 --fixture-dir tests/fixtures/fda/run` after `fetch` in
`.github/atlas-run-commands.txt`.

## When to regenerate

- After an atlas run adds or changes letters that red pen should cite.
- After a change to the topic patterns (`src/p192/atlas/precedents.py`), the violation splitter
  (`src/p192/atlas/violations.py`) or the letter parser. `tests/atlas/test_precedents.py`
  rebuilds the Sun Pharma and Viatris records from `tests/fixtures/fda/` and fails when they no
  longer match the committed file.
- Not on a schedule. Each regenerated file needs a person to read every changed excerpt.

## Why

- Red pen must run offline and give the same output every time, in fresh cloud sessions and in
  CI. `data/` is gitignored, so `data/processed/` does not exist there, and nobody reviews it. A
  small committed file of public FDA text, reviewed in its pull request, gives every session
  the same evidence.
- Quoting one sentence keeps each claim checkable: the URL and violation number take a reader
  to the exact place in FDA's letter.
- Fixed patterns are deterministic and reviewable, but they miss points made in other words.
  For example, Eugia (2024) says the investigation "did not adequately consider the operators
  who performed the cleaning as the likely source of the contamination" (RP001's point, but
  without the words "root cause"). Tentamus (2026) replaced a "Too Numerous to Count" result
  with a passing one without an investigation (RP006's point), but its findings never say
  "invalidated" or "retested"; only its requests do. Hence "lower bound".
- The patterns also reject sentences that name a topic without finding fault, such as
  "Well-documented, thorough, and scientifically sound investigations are necessary to identify
  the root cause and implement effective CAPA." Tests keep those cases.

## Revisit when

- Form 483 observation data arrives (status item 1). Observation-level text may make better
  precedents than warning letters.
- Red pen gains checks that rest on other sections, or the atlas goes beyond the India search.
  Then generate one file per section or scope, each with its own metadata.
- The project decides where derived tables live (status item 3). The command could then read a
  run's pages from that place instead of a run branch.
