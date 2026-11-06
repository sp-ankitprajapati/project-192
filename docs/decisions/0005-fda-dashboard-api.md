# 0005: Per-plant Form 483 citations come from FDA's Data Dashboard API, with the owner's key

Date: 2026-11-06. Status: accepted; not yet run against the real API.

## Decision

- Form 483 citations per inspection (FEI, firm, address, country, inspection end date, program
  area, the Act or CFR provision cited, and FDA's short and long description) come from FDA's
  Data Dashboard API, `inspections_citations`. It is the official channel FDA offers for this
  data. We do not scrape the dashboard's web pages instead.
- FDA issues API credentials to a person. They belong to the repository owner and live only in
  the repository secrets `FDA_DASHBOARD_USER` (the registered email) and `FDA_DASHBOARD_KEY`. The
  `atlas-run` workflow passes them to the atlas as environment variables. They never appear in
  code, commits, the HTTP cache or run logs:
  - `Credentials` hides the key in its text form.
  - The cache key is the URL plus a hash of the JSON body; headers are never stored.
  - Errors from FDA are printed with the email and key replaced, because run logs are committed.
  - Without credentials, `citations` exits with code 4 and names the two variables to set.
- The same politeness as for fda.gov applies: requests at least 5 seconds apart, robots.txt
  checked on the API's host, a stop at the first bot-protection page. FDA's API returns at most
  5,000 rows per request; `fetch_citations` pages with `start` and checks FDA's total.
- A reply FDA marks as an error is never cached, so a corrected request is sent again on the next
  run. FDA's body `statuscode` 400 means success and 412 means no results (FDA's numbering).
- `sites --citations` joins the citations to site profiles by FEI, counting the inspections
  whose 483 cites each 21 CFR section. A plant with 483 citations but no warning letter gets a
  profile of its own, which widens the atlas from warning-letter plants to inspected plants.

## Unverified until the first real run

The client follows FDA's documentation (https://datadashboard.fda.gov/oii/api/index.htm, read
2026-11-06); no real reply has been seen. Tests use synthetic replies shaped like FDA's examples.
On the first run, check:

- that the `CountryName` filter is accepted (FDA documents `FEINumber` and date filters);
- the form of `ActCFRNumber` (the atlas expects "21 CFR 211.192"), `State` and `ProgramArea`;
- that `api-datadashboard.fda.gov/robots.txt` lets us in. Our client treats a 401 or 403 for
  robots.txt as "disallow everything", so an API host that answers robots.txt that way would
  stop the run with exit code 2. If that happens, decide it here rather than in code.

Then record the answers in CLAUDE.md's domain notes and drop the `TODO(verify)` in
`src/p192/atlas/dashboard.py`.

## First real run

Push to branch `atlas/run-5`, whose Actions cache holds the 55 India letters, so they are not
downloaded again. Use these lines in `.github/atlas-run-commands.txt`:

```
list --search India
fetch --limit 60
citations --country India --since 2021-01-01 --program-area Drugs
sites --country India --citations data/processed/form483_citations.jsonl
```

## Why

- The plant-level view is the point of the atlas, and 483s are more common than warning
  letters, so most Indian drug plants that FDA inspected appear only here.
- Keeping the key in repository secrets lets the GitHub Actions runner use it without anyone
  pasting it into a chat or a file.

## Revisit when

- FDA changes the API or its terms, or publishes the same data as an official bulk download.
