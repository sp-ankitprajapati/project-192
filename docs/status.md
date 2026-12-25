# Status and next steps

Updated 2026-12-25. CLAUDE.md imports this file, so every Claude Code session starts with it.
Update it when a piece of work lands.

## Done

- **Inspection atlas** (`src/p192/atlas/`). `list --search India` reads FDA's warning-letter
  listing through the page's own JSON endpoint; `fetch` downloads drug CGMP letters and
  extracts the plant's FEI and address, country and Indian state, 21 CFR sections cited in
  violation headings, FD&C Act sections and ICH references; `sites --country India` builds
  one profile per plant, with the source letter for every count. `find_violations`
  (`atlas/violations.py`) splits a letter into its numbered violations.
- **First India run.** 55 drug CGMP letters, May 2021 to October 2026; 54 concern plants in
  India, each with its state. Log: `docs/runs/atlas-run-42180018472.txt`. The pages and tables
  are on the `atlas-data` branch (see below) and on `atlas/run-5`.
- **Red pen v0** (`src/p192/redpen/`). Seven deterministic checks (RP001 to RP007) on a
  de-identified investigation report; each flag names its rule and the report paragraph.
- **Red pen precedents** (decision 0003). Flags RP001, RP002, RP003, RP006 and RP007 now carry
  FDA warning-letter precedents: company, FEI, MARCS-CMS number, date, violation number and one
  verbatim sentence of FDA's findings, with the scope printed beside every count. The 31 records
  from 14 letters are in `src/p192/redpen/precedents.jsonl`, generated offline by
  `python -m p192.atlas precedents` from the run-5 pages, and every match was checked by hand.
  RP004 and RP005 (ICH Q10) have none in v1. Of the 54 Indian-plant letters, 16 cite 21 CFR
  211.192 in violation parentheses, and in 15 it heads a numbered violation; Kenil (2025) cites
  it only inside a quality-unit violation. Each flag quotes a different letter, the human-error
  flag prefers one naming human or analyst error, and RP003's are marked "on a related point".
- **Form 483 national baseline** (decision 0004). `atlas observations` reads FDA's yearly
  Inspection Observations file (FY2025 saved in `tests/fixtures/fda/observations/`; FY2021 to
  FY2024 on branch `atlas/run-6`). Red pen flags on 21 CFR 211.192 show the matching FDA
  observation type, its FY2025 count and rank among drug observations, and the file's URL.
- **Form 483 citations per plant** (decision 0005). `atlas citations` reads FDA's Data
  Dashboard API with the owner's credentials (repository secrets), and `sites --citations` adds
  each plant's 483 inspections to its profile. First real run 2026-11-06: 657 drug citations from
  154 inspections at 143 Indian plants since September 2021; 21 CFR 211.192 is cited in 71 of the
  154 inspections, second to 211.22 (73). With warning letters, the atlas profiles 180 Indian
  plants, 126 of them known only from their 483s.
- **Red pen plant history** (decision 0007). `--fei` and `--atlas` add what FDA already cited at
  the named plant: its 483 inspections and warning letters, and under each flag whether FDA cited
  the same observation there. `atlas citations` writes `form483_citations.meta.json` (scope,
  retrieval time, FDA's caveat), which the weekly run publishes beside the data.
- **Atlas data home** (decision 0006). The `atlas-data` branch holds the India tables, the
  letter pages and run logs; `atlas-weekly` refreshes it every Wednesday and downloads only new
  letters. Seeded from atlas run 42180018472; the first weekly run (42207491009, by hand)
  downloaded no letters and made three requests to FDA.
- **FDA downloads** run on GitHub Actions (`atlas-run`; decision 0002), because cloud Claude
  sessions on claude.ai cannot reach fda.gov.
- **Red pen second reader** (decision 0009). An LLM reads the report for the same seven
  checks; findings are kept only when their quote is found in the cited paragraph, and are shown
  as suggestions beside the checklist (`--second-reader`). `python -m p192.redpen.evaluate`
  scores both on 16 synthetic labelled reports: checklist precision 73% / recall 69%; second
  reader (Gemini Flash-Lite) 100% / 81%; both together 80% / 100% (eval run 51795612063). The `redpen-eval` workflow runs the model version on GitHub Actions, with Anthropic or
  Google Gemini (decision 0010).
- **Plant briefs** (decision 0008). `atlas brief --fei ...` writes a one-page HTML brief of a
  plant's public FDA record, every figure sourced, for first conversations with QA teams.
  Briefs for the first 10 outreach plants were made on 2026-11-07 from `atlas-data`.

## Next, in order

1. Customer discovery: 10 calls with QA people at Indian plants whose 483s cite 21 CFR 211.192,
   proposed by 4 December 2026. The kit (targets, messages, interview guide) is a Claude doc
   outside the repository; call notes stay out of GitHub, like any plant's information.
2. Widen the atlas beyond the "India" search when Phase 0 needs other countries.

## Open items for the repository owner

- The "Protect main" ruleset exists but is switched off (GitHub: Settings > Rules).
- Old branches to delete (their work is merged; Claude's sessions cannot delete branches):
  `atlas/run-1` to `atlas/run-4`, `feat/atlas-warning-letters`, `feat/redpen-v0`,
  `feat/atlas-actions-run`, `docs/status-handoff`, `feat/redpen-precedents`,
  `feat/form483-baseline`, `feat/dashboard-citations`, `feat/atlas-weekly`,
  `fix/redpen-examples`, `docs/status-phase0`, `fix/form483-join`, `feat/redpen-plant-history`,
  `feat/atlas-brief`, `feat/redpen-second-reader`, `feat/second-reader-gemini`,
  `fix/gemini-model-pick`, `fix/gemini-timeout`, `fix/gemini-quota`, `docs/eval-results`,
  `eval/run-1` to `eval/run-4` (failed or checklist-only runs). Keep `eval/run-5` (the run behind
  decision 0009's results), and keep `atlas-data`, `atlas/run-5` (the source
  named in decision 0003) and `atlas/run-6` (FY2021 to FY2024 Inspection Observations files).

## Working in a Claude Code cloud session (the Code tab)

- The default **Trusted** network reaches GitHub and PyPI, and uv, pytest and ruff come
  pre-installed, so `uv sync` and `uv run pytest -q` work.
- For FDA data, push an `atlas/run-<n>` branch (see CLAUDE.md). An environment with
  **Custom** network access can allow `www.fda.gov`, but whether FDA's bot protection serves
  Anthropic's cloud is untested. If it doesn't, the atlas stops with exit code 3 and says why.
