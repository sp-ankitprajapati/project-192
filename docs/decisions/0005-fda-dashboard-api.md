# 0005: Per-plant Form 483 citations come from FDA's Data Dashboard API, with the owner's key

Date: 2026-11-06. Status: accepted; first real run on 2026-11-06 (atlas-weekly 42208549288).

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

## Checked on the first real run

The client was written from FDA's documentation (https://datadashboard.fda.gov/oii/api/index.htm,
read 2026-11-06) and tested against a fake API. The first real reply (atlas-weekly 42208549288)
settled the four open points:

- the `CountryName` filter is accepted: "India" since 2021-01-01 gave 1,429 citations, 657 of
  them in drug inspections (154 inspections at 143 plants, ending 2021-09-17 to 2026-08-14);
- `ActCFRNumber` reads like "21 CFR 211.194(a)(2)", so every drug citation maps to a section;
  `ProgramArea` includes "Drugs"; `State` is empty for Indian plants, but `City` is given, so a
  483-only plant gets its state from its city when the city is a hub the atlas knows;
- the API host's robots.txt did not stop the run;
- `CitationID` matches "Cite ID" in the yearly Inspection Observations files (114 of 114 drug
  IDs that appear in the FY2025 file), so plant-level and national counts can be compared.

The first run also showed that a letter can name other plants' FEIs. Joining 483s on every FEI
a letter mentions counted two inspections twice, so profiles now join only on the plant's own FEI.

## First real run

Once the secrets are set, run the `atlas-weekly` workflow by hand: on GitHub, open Actions,
choose atlas-weekly and press "Run workflow". It already runs
`citations --country India --since 2021-01-01 --program-area Drugs --refresh` and adds the
result to the site profiles (decision 0006). Its log lands in `runs/` on the `atlas-data` branch.

## Why

- The plant-level view is the point of the atlas, and 483s are more common than warning
  letters, so most Indian drug plants that FDA inspected appear only here.
- Keeping the key in repository secrets lets the GitHub Actions runner use it without anyone
  pasting it into a chat or a file.

## Revisit when

- FDA changes the API or its terms, or publishes the same data as an official bulk download.
