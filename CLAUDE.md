# Project 192

AI investigation desk for drug-plant quality (QA) teams. Named after US rule 21 CFR 211.192:
every unexplained discrepancy in drug manufacturing must be thoroughly investigated. Inadequate
investigations are one of FDA's most frequently cited GMP violations.

## Where we are (update this section when the phase changes)

Phase 0, November-December 2026. Only two things are in scope:

1. **Inspection atlas**: ingest public FDA warning letters and Form 483 citation data, and build
   a profile per drug facility, starting with Indian sites.
2. **Red pen v0**: given a de-identified deviation or out-of-specification (OOS) investigation,
   flag what an FDA investigator would attack, with the rule and the evidence for every flag.

Not in scope yet: drafting investigations, customer integrations, logins, UI polish, multi-tenancy.

## Non-negotiable rules

- **No customer data in this repo or this codespace, ever.** Only public documents (FDA, EMA,
  CDSCO, ICH) and synthetic examples we write ourselves. Anything a plant shares stays outside
  GitHub until there is a signed data agreement and a separate, secure environment.
- `data/` is gitignored. Downloads go in `data/raw/`, derived files in `data/processed/`.
  Never read, write or list `data/private/`.
- **Every flag or claim must cite its source**: the regulation or guidance section, plus the
  document id and page or paragraph it rests on. Output without a source is a bug.
- Never invent regulations, guidance wording, citation counts or FDA statistics. If unsure, say
  so in a comment and leave a `TODO(verify)`.
- No secrets in code or commits. Read keys from environment variables. The app's Claude API key
  is `P192_ANTHROPIC_API_KEY`, never `ANTHROPIC_API_KEY` (that name would change how Claude Code
  itself bills).
- Scrapers: generic user agent (never a personal email), respect robots.txt, pause between
  requests, cache every download so the same file is never fetched twice.

## Stack and commands

Python 3.12, managed with uv. Tests with pytest, lint and format with ruff.

- `uv sync` installs or refreshes the environment
- `uv run pytest -q` runs the tests; they must pass before every commit
- `uv run ruff check . --fix` and `uv run ruff format .` lint and format
- `uv add <package>` adds a dependency; ask first and prefer the standard library
- Commit `uv.lock` whenever dependencies change

## Layout

- `src/p192/atlas/`: FDA data ingestion and per-site profiles
- `src/p192/redpen/`: the investigation critic
- `src/p192/common/`: shared helpers (HTTP cache, text extraction, citations)
- `tests/`: mirrors `src/`; fixtures in `tests/fixtures/` (public or synthetic only)
- `docs/decisions/`: one short file per significant decision, named `NNNN-title.md`

## How to work

- One branch per task (`feat/...`, `fix/...`), small commits, then a pull request with
  `gh pr create`. Never push to `main`; CI must pass before merge.
- For anything touching more than one or two files, write a short plan first and wait for approval.
- Test parsers against real public samples saved as fixtures.
- Small, typed functions. Plain dataclasses over frameworks.
- When you verify a fact about an FDA data source, file format or GMP rule that future sessions
  need, add it to "Domain notes" below with a link.

## Glossary

- **Deviation**: a departure from an approved procedure or specification during manufacturing.
- **OOS**: an out-of-specification lab result; FDA has a dedicated guidance on investigating them.
- **CAPA**: corrective and preventive action.
- **Form 483**: the list of observations FDA investigators hand over at the end of an inspection.
- **Warning letter**: a public FDA letter citing significant violations, usually after an inspection.
- **ALCOA+**: data-integrity principles (attributable, legible, contemporaneous, original,
  accurate, plus complete, consistent, enduring, available).
- **Revised Schedule M**: India's GMP rules, the standard for all drug units from 1 January 2026.

## Domain notes

(Add verified facts about data sources and formats here, each with a link.)
