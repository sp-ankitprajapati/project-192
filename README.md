# Project 192

AI investigation desk for drug-plant quality teams. Phase 0: an inspection atlas built from public
FDA data, and a "red pen" that critiques de-identified investigations the way an inspector would.

## Develop

Everything runs in GitHub Codespaces; nothing is installed on a laptop.

1. **Code > Codespaces > Create codespace on main** (or connect from VS Code with the GitHub
   Codespaces extension).
2. Wait for setup to finish: Python 3.12, uv, GitHub CLI and Claude Code install automatically.
3. Open the Claude Code panel (Spark icon) and sign in.

```bash
uv run pytest -q          # tests
uv run ruff check . --fix # lint
uv run ruff format .      # format
```

Read `CLAUDE.md` before contributing; its data rules are not optional.

## Inspection atlas

FDA's site needs open internet: run these in the Codespace, or push a branch named
`atlas/run-<n>` to run the lines of `.github/atlas-run-commands.txt` on GitHub Actions (see
`docs/decisions/0002-fda-downloads.md`). Downloads are slow on purpose: at least 5 seconds apart,
and 30 for fda.gov, whose robots.txt asks for it. They respect robots.txt, stop at the first
bot-protection page, and are cached under `data/raw/http_cache/`, so nothing is fetched twice.

```bash
uv run python -m p192.atlas probe          # fetch FDA's warning-letter listing once, report its structure
uv run python -m p192.atlas list --search India  # listing rows -> data/processed/warning_letters.jsonl
uv run python -m p192.atlas fetch --limit 60  # drug CGMP letters -> warning_letter_facts.jsonl
uv run python -m p192.atlas summary        # rules cited in violation headings, overall and for India
uv run python -m p192.atlas sites --country India  # one profile per plant (FEI)
uv run python -m p192.atlas save-fixtures  # copy 3 cached letters into tests/fixtures/fda/
uv run python -m p192.atlas download URL --to FILE  # one polite, cached download
uv run python -m p192.atlas observations --file FY2025.xlsx --fiscal-year 2025 \
  --section 211.192             # FDA's national Form 483 counts, from a saved file
uv run python -m p192.atlas citations --country India --since 2021-01-01 \
  --program-area Drugs          # Form 483 citations per inspection; needs FDA API credentials
uv run python -m p192.atlas sites --country India --citations data/processed/form483_citations.jsonl
uv run python -m p192.atlas precedents --section 211.192 --country India \
  --refs ROWS.jsonl --pages SAVED_PAGES_DIR --scope "..."  # red pen precedents, offline
uv run python -m p192.atlas brief --fei 3012932394 --atlas ../atlas-data/india \
  --out-dir briefs              # one-page HTML brief of a plant's FDA record, offline
```

`brief` writes a one-page brief of a plant's public FDA record for a first conversation with its
QA team: its latest Form 483, its warning letters, FDA's and India's figures for investigations
(21 CFR 211.192) and two sentences from other plants' warning letters, each with its source.
Print it to PDF from a browser, on A4 (`docs/decisions/0008-plant-briefs.md`).

`precedents` reads saved letter pages only, never fda.gov. It writes
`src/p192/redpen/precedents.jsonl` and its scope, `precedents.meta.json`. The exact command
and when to rerun it are in `docs/decisions/0003-redpen-precedents.md`; never edit those files
by hand.

The `atlas-weekly` workflow keeps the India atlas current on the `atlas-data` branch: every
Wednesday it checks FDA's listing, downloads only new letters, and commits the tables, pages and
log there (`docs/decisions/0006-atlas-data-branch.md`).

`observations` reads a saved copy of FDA's yearly "Inspection Observations" spreadsheet and, with
`--redpen-out`, writes red pen's Form 483 baseline, `src/p192/redpen/form483.json`
(`docs/decisions/0004-redpen-form483-baseline.md`).

The parsers are tested against real FDA pages and files saved in `tests/fixtures/fda/`, with
expected values checked by hand against the source; what was learned is in CLAUDE.md's domain
notes.

## Red pen

Flags what an inspector would question in a de-identified investigation report (Markdown or
plain text). Each flag quotes the paragraph it rests on and cites the rule behind it. It is a
fixed checklist with no AI model: the same report always gives the same flags.

```bash
uv run python -m p192.redpen tests/fixtures/synthetic/investigations/weak_human_error.md
uv run python -m p192.redpen report.md --json
uv run python -m p192.redpen report.md --fei 3008461619 --atlas ../atlas-data/india
```

With `--fei`, red pen also says what FDA has already cited at that plant: its Form 483
inspections and warning letters from the atlas files in `--atlas`, and under each flag whether
FDA cited the same observation there (`docs/decisions/0007-redpen-plant-history.md`). The report
stays de-identified; the FEI is FDA's public facility number.

Add `--second-reader` to also ask an LLM the same questions. It catches paraphrases and
negations the checklist misses; each suggestion must quote the paragraph it rests on, and
the quote is checked against the report before it is shown (decision 0009). Score both on the
labelled synthetic set with `uv run python -m p192.redpen.evaluate [--llm]`. On 16 labelled
synthetic reports: checklist precision 73% / recall 69%; second reader (Gemini Flash-Lite)
100% / 81%; both together 80% / 100%.

v0 checks: human error without other causes ruled out (RP001), no look at other batches or
products (RP002), no written conclusion (RP003), training-only CAPA (RP004), no effectiveness
check (RP005), OOS result set aside without an assignable cause (RP006), no CAPA at all (RP007).
Rule cards live in `src/p192/redpen/rules.py`; summaries are paraphrases, and exact quotes are
stored only where checked against the source.

Flags that rest on 21 CFR 211.192 (RP001, RP002, RP003, RP006, RP007) also show FDA precedent:
how many warning letters' findings make the same point, printed with the scope of the letters
searched, and the newest letter's own sentence with its company, FEI, MARCS-CMS number, date and
violation number. `--json` gives every matching record. The counts are lower bounds, because
letters are matched by fixed wording patterns, and each match was checked by hand. RP004 and
RP005 rest on ICH Q10 and have no precedents yet.

The same five flags show a Form 483 baseline: the FDA observation type that matches the flag (or
is related to it), how many times FDA cited it on drug Form 483s in the latest fiscal year, its
rank among all drug observation types, and the FDA file it comes from. These are national
counts, not per plant, and FDA notes that 483s prepared by hand are missing from them.
