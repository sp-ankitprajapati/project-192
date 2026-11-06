# Status and next steps

Updated 2026-11-06. CLAUDE.md imports this file, so every Claude Code session starts with it.
Update it when a piece of work lands.

## Done

- **Inspection atlas** (`src/p192/atlas/`). `list --search India` reads FDA's warning-letter
  listing through the page's own JSON endpoint; `fetch` downloads drug CGMP letters and
  extracts the plant's FEI and address, country and Indian state, 21 CFR sections cited in
  violation headings, FD&C Act sections and ICH references; `sites --country India` builds
  one profile per plant, with the source letter for every count.
- **First India run.** 55 drug CGMP letters, May 2021 to October 2026; 54 concern plants in
  India. Log: `docs/runs/atlas-run-42180018472.txt`. The 55 letter pages and the derived
  tables (`warning_letters.jsonl`, `warning_letter_facts.jsonl`, `sites.jsonl`) are on branch
  `atlas/run-5` only, because `data/` is gitignored.
- **Red pen v0** (`src/p192/redpen/`). Seven deterministic checks (RP001 to RP007) on a
  de-identified investigation report; each flag names its rule and the report paragraph.
- **FDA downloads** run on GitHub Actions (`atlas-run`; decision 0002), because cloud Claude
  sessions on claude.ai cannot reach fda.gov.

## Next, in order

1. **Form 483 citation data** (Phase 0, item 1; not started). FDA publishes inspection
   observation data by fiscal year on its "Inspection Observations" page. TODO(verify): the
   page URL and the file columns; save a real file with `download` before writing a parser.
2. **Connect the atlas to red pen.** Back each red pen flag with real warning-letter evidence:
   RP001, RP002, RP003, RP006 and RP007 cite 21 CFR 211.192, which appears in the violation
   headings of 16 of the 54 Indian-plant letters (run log above); link those letters.
3. **A home for derived tables** that later sessions can read without re-downloading, for
   example a data branch that a scheduled `atlas-run` on main updates. Decide first and record
   it in `docs/decisions/`.
4. Widen the atlas beyond the "India" search when Phase 0 needs other countries.

## Open items for the repository owner

- The "Protect main" ruleset exists but is switched off (GitHub: Settings > Rules).
- Old branches to delete: `atlas/run-1` to `atlas/run-4`, `feat/atlas-warning-letters`,
  `feat/redpen-v0`, `feat/atlas-actions-run`. Keep `atlas/run-5`.

## Working in a Claude Code cloud session (the Code tab)

- The default **Trusted** network reaches GitHub and PyPI, and uv, pytest and ruff come
  pre-installed, so `uv sync` and `uv run pytest -q` work.
- For FDA data, push an `atlas/run-<n>` branch (see CLAUDE.md). An environment with
  **Custom** network access can allow `www.fda.gov`, but whether FDA's bot protection serves
  Anthropic's cloud is untested. If it doesn't, the atlas stops with exit code 3 and says why.
