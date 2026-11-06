# 0004: Red pen's Form 483 baseline comes from FDA's yearly Inspection Observations file

Date: 2026-11-06. Status: accepted.

## Decision

- Each red pen flag that rests on 21 CFR 211.192 also shows a Form 483 baseline: how many times
  FDA cited the corresponding observation type on drug Form 483s in the latest fiscal year, its
  rank among all drug observation types, and the FDA file the numbers come from.
- The source is FDA's "Inspection Observations" spreadsheet for FY2025, Drugs tab, saved by atlas
  run 42204150508 and committed as `tests/fixtures/fda/observations/inspection-observations-fy2025.xlsx`
  (216 KB).
- `src/p192/redpen/form483.json` is written from that file by
  `python -m p192.atlas observations --redpen-out` and never edited by hand.
  `tests/atlas/test_observations.py` rebuilds it from the fixture and fails if they differ.
- Which observation type each check corresponds to is our judgment. It lives in
  `src/p192/redpen/form483.py` with a one-line reason, and the output labels it "matching" when
  FDA's own wording states the check's finding, or "related" when it covers it more broadly.

| Red pen check | FDA cite | FDA's short description | Fit |
| :- | :- | :- | :- |
| RP001 human error without other causes ruled out | 2027 | Investigations of discrepancies, failures | related |
| RP002 no look at other batches or products | 2028 | Extent of discrepancy, failure investigations | matching |
| RP003 no written conclusion | 4402 | Written record of investigation incomplete | matching |
| RP006 OOS result set aside without an assignable cause | 2027 | Investigations of discrepancies, failures | related |
| RP007 no CAPA recorded | 4402 | Written record of investigation incomplete | related |
| RP004, RP005 (ICH Q10) | none | | |

FDA's long descriptions behind the two "matching" rows: cite 2028, investigations "did not extend
to [other batches of the same drug product] [other drug products that may have been associated
with the specific failure or discrepancy]"; cite 4402, written records of investigations "do not
[always] include the conclusions and follow-up". Neither the warning-letter precedents nor the
483 data has an observation specific to OOS results under 21 CFR 211.192, so RP006 uses the
general one, whose wording covers "the failure of a batch or any of its components to meet any
of its specifications".

## What the FY2025 file says (Drugs tab)

- 316 observation types, cited 2,837 times on 713 drug 483s in FDA's system, for inspections
  ending 10/1/2024 to 9/30/2025.
- 21 CFR 211.192 has five observation types: 2027 cited 164 times (rank 2), 4402 32 (rank 16),
  4576 "No written record of investigation" 22 (rank 29), 2026 "Quality control unit review of
  records" 9 (rank 63) and 2028 9 (rank 63).
- Cite 2027 was the second most cited drug observation type in each of FY2021 to FY2025 (49,
  104, 114, 134 and 164 times), after 21 CFR 211.22(d) (cite 1105). The other years' files are
  on branch `atlas/run-6`.

## Why

- They are FDA's own counts and wording in a public file, so every number in red pen's output
  traces to one row (tab and Cite ID) of one file.
- National counts calibrate a flag. FDA writes its general investigation observation (2027)
  about eighteen times as often as the specific "did not extend to other batches" one (2028).
- The file is small and changes once a year, so committing it costs little.

## Limits

- These are national totals over all drug inspections: not Indian plants, and not per plant.
- In FDA's words: "This table does not represent the complete set of 483's issued during the
  fiscal year as some 483's were manually prepared and not available in this format."
- Raw counts depend on how many inspections FDA ran (215 drug 483s in FY2021, 713 in FY2025), so
  red pen shows one year with its rank, not a trend.

## How to regenerate

When FDA posts a new fiscal year's file (the page's links are read by `observation_file_links`):

1. Add a `download` line for it to `.github/atlas-run-commands.txt` on an `atlas/run-<n>` branch
   and push the branch.
2. Replace the fixture with the new year's file and run:

```bash
uv run python -m p192.atlas observations --file tests/fixtures/fda/observations/<file>.xlsx \
  --fiscal-year <year> --section 211.192 --file-url "<the file's URL on fda.gov>" \
  --redpen-out src/p192/redpen/form483.json
```

3. Update the expected numbers in `tests/atlas/test_observations.py` from the new file, and check
   that the cite IDs in `CHECK_OBSERVATIONS` still exist (`tests/redpen/test_form483.py` fails if
   one is gone).

## Revisit when

- Per-inspection 483 citations arrive from FDA's Data Dashboard API (status item 1). Then the
  atlas can show which observations each Indian plant received, and red pen can compare a
  report with that plant's own history.
