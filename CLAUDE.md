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

Current status, next steps and open items: @docs/status.md (update it when work lands).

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
- Scrapers: send the HTTP library's own default user agent (never a personal email, never a
  disguised browser), respect robots.txt including its Crawl-delay, pause between requests,
  cache every download so the same file is never fetched twice, and stop at the first
  bot-protection page instead of retrying or working around it.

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
- Download FDA data from the Codespace or with the `atlas-run` GitHub Actions workflow: push a
  branch named `atlas/run-<n>`, with `.github/atlas-run-commands.txt` listing the atlas commands
  to run; the run log, fixtures and derived tables are committed back to that branch.
  The `atlas-weekly` workflow keeps the India atlas current on the `atlas-data` branch; read it
  with `git show origin/atlas-data:india/sites.jsonl` (decision 0006).
  Claude's cloud sessions on claude.ai cannot reach fda.gov (blocked by their network policy), so
  code written there is tested offline (fake local server, fixtures) and run for real elsewhere.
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

- 21 CFR 211.192 (investigations of discrepancies) has historically been among FDA's most
  frequently cited drug-inspection observations, and was the most cited in FY2020.
  https://www.pharmaceuticalonline.com/doc/fda-fy-drug-inspection-observations-and-trends-0002
- FDA's first warning letter with a section on inappropriate AI use (Purolea Cosmetics Lab,
  2 April 2026) cited a firm whose AI agents generated specifications, SOPs and master records
  without proper review by the quality unit. Our outputs are drafts and critiques for qualified
  people to review, never final GMP records.
  https://www.pharmaceuticalonline.com/doc/fda-s-first-cgmp-enforcement-action-on-ai-misuse-in-drug-manufacturing-0001
- ICH Q10 (Step 4, 4 June 2008): the CAPA system is section 3.2.2. Its main text asks for a
  structured, risk-proportionate investigation aimed at the root cause; evaluating CAPA
  effectiveness appears in Table II (commercial manufacturing), not in 3.2.2's main text.
  https://www.nihs.go.jp/dbcb/TEXT/Q10.pdf
- FDA's OOS guidance, "Investigating Out-of-Specification (OOS) Test Results for Pharmaceutical
  Production", is Revision 1 (May 2022), replacing the October 2006 version.
  https://gmp-compliance.org/gmp-news/fda-updates-guidance-on-investigating-out-of-specification-oos-test-results-for-pharmaceutical-production
- The EU's draft GMP Annex 22 (July 2025) keeps generative AI and LLMs out of critical GMP
  applications and allows them in non-critical work with qualified human review.
  https://www.pharmtech.com/view/europe-tried-to-ban-generative-ai-from-critical-gmp-the-ban-may-not-survive-it-does-not-matter-
- fda.gov sits behind Akamai bot protection. On 2026-11-06, from GitHub Actions runners, a
  custom research user agent got a 302 to `/apology_objects/abuse-detection-apology.html`
  (even for robots.txt), while Python's and curl's default user agents got normal pages.
  Logs: `docs/runs/atlas-run-42173676375-network.txt` (blocked) and
  `docs/runs/atlas-run-42174273491-network.txt` (library default served).
- FDA's robots.txt gives every crawler not named in it `Crawl-Delay: 30` (seconds) and
  disallows paths such as `/node/` and `/search/`; the warning-letter pages and
  `/datatables/views/ajax` are allowed. Copy saved 2026-11-06: `tests/fixtures/fda/robots.txt`.
  https://www.fda.gov/robots.txt
- The warning-letter listing page's HTML holds only its first 10 rows. The rest come from a
  server-side DataTables endpoint, `/datatables/views/ajax` (view `warning_letter_solr_index`),
  whose parameters are in the page's Drupal settings; 3,797 letters on 2026-11-06. The
  full-text box (`search_api_fulltext`) also matches prefixes: "India" finds "Indiana".
  FDA's "Data export" Excel file has no letter links and stops at 1,000 rows.
  https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/compliance-actions-and-activities/warning-letters
- Recent CDER warning letters open with a "Recipient:" block (name, title, company, postal
  address ending in the country) before "Issuing Office:", and greet with "To Mr. X:" rather
  than "Dear". Sites are named by FEI as "(FEI) 3035364398" or "FEI 3035364398"; "21 CFR,
  parts 210 and 211" refers to the whole rule book, not a single citation.
  Example: `tests/fixtures/fda/guangdong-bangze-medicine-co-ltd-734509-10262026.html`
- The recipient is often a head office, not the inspected plant: letters to Viatris
  (Canonsburg, PA) and Baxter (Deerfield, IL) concern plants in Pithampur and Ahmedabad, and
  Sun Pharma's letter goes to Mumbai about its Halol plant. The plant's address is in the
  sentence "...inspected your drug manufacturing facility, <name>, FEI <n>, at <address>,
  from <dates>". Checked on 55 letters, 2021-2026 (`docs/runs/atlas-run-42180018472.txt`).
  Example: `tests/fixtures/fda/viatris-inc-690897-12192024.html`
- Each numbered violation ends with its rule in parentheses, "(21 CFR 211.192)". 21 CFR 211.34
  appears in many CGMP letters (23 of the 55 India letters) only as advice to hire "a
  consultant qualified as set forth in 21 CFR 211.34", so counting every mention inflates it.
  Letters to API makers cite FD&C Act section 501(a)(2)(B), often with ICH Q7, and usually no
  Part 211 section at all.
  Examples: `tests/fixtures/fda/sun-pharmaceutical-industries-ltd-636199-10162023.html`,
  `tests/fixtures/fda/hikal-limited-709370-08202025.html`
- A numbered violation runs from its numbered heading to the next one, and the last one ends
  at the first closing section ("Data Integrity Remediation", "CGMP Consultant Recommended",
  "Conclusion" and others). Inside a violation, FDA's findings come first, and
  "In response to this letter" starts its requests; that holds for all 15 India-run
  violations headed 21 CFR 211.192. Some violations contain numbered lists of their own
  (Intas, July 2023; Indoco 2024). A quality-unit violation can cite other sections in its
  sub-findings: Kenil (2025) cites 21 CFR 211.192 only that way. Two India letters number no
  violations (Jagsonpal 2025, Madhu Instruments 2024). Checked on the 55 letters of run
  42180018472 (`src/p192/atlas/violations.py`, decision 0003).
  Example: `tests/fixtures/fda/viatris-inc-690897-12192024.html`
- FDA's Form 483 FAQ says a 483 is issued to firm management at the end of an inspection when
  investigators observe conditions that in their judgment may violate the FD&C Act, and that it
  "does not constitute a final Agency determination". Plant briefs quote those words (decision
  0008). Checked 2026-11-07.
  https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/inspection-references/fda-form-483-frequently-asked-questions
- FDA's yearly "Inspection Observations" files (Excel, FY2006 to FY2025 on 2026-11-06) count
  Form 483 observations nationally. Program-area tabs (Drugs, Devices, ...) have the columns
  Citation Program Area, Cite ID (or "Cite Id"), Reference Number, Short Description, Long
  Description and Frequency: one row per observation type, most cited first. References are
  "21 CFR ..." or "FDCA ...". The Summary tab gives 483s issued per program area and the
  inspection window; FY2021 to FY2023 put it a few columns further right. FDA says the files miss
  483s prepared by hand. On the page, most file links are relative; FY2024's is absolute.
  Example: `tests/fixtures/fda/observations/inspection-observations-fy2025.xlsx` (decision 0004).
  https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/inspection-references/inspection-observations
- Per-inspection Form 483 citations (FEI, firm, address, country, inspection end date, program
  area, Act or CFR number, short and long description) come from FDA's Data Dashboard API. It
  needs credentials requested through FDA's OII Unified Logon; requests are POST with
  `Authorization-User` and `Authorization-Key` headers, at most 5,000 rows per response.
  https://datadashboard.fda.gov/oii/api/index.htm
- Checked on the first real reply (atlas-weekly run 42208549288, 2026-11-06): the
  `CountryName` filter works ("India", inspections ending since 2021-01-01: 1,429 citations, 657
  of them in ProgramArea "Drugs", from 154 inspections at 143 plants). `ActCFRNumber` reads like
  "21 CFR 211.194(a)(2)". `State` is empty for Indian plants; `City` is given. `CitationID` is
  the same ID as "Cite ID" in the yearly Inspection Observations files: all 114 drug citation IDs
  that appear in the FY2025 file match its reference and short description. A letter can name
  other plants' FEIs (Eugia 2026 names two other Eugia units), so 483 data joins a profile only
  on the plant's own FEI. Data: `india/form483_citations.jsonl` on the `atlas-data` branch.
