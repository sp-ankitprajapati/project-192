# 0007: Red pen compares a report with its plant's own FDA history

Date: 2026-11-06. Status: accepted.

## Decision

- `python -m p192.redpen report.md --fei <FEI> --atlas <folder>` adds the plant's own FDA history
  to red pen's output. The person running red pen names the plant by its FEI, FDA's public
  facility number. The report itself stays de-identified.
- The history is read from atlas files on disk: `sites.jsonl`, `form483_citations.jsonl` and
  `form483_citations.meta.json`, as the atlas writes them to `data/processed/` or the `atlas-data`
  branch publishes them in `india/`. Red pen never downloads anything.
- Once per report, red pen prints the plant's name and place as FDA records them, how many
  inspections with a Form 483 and how many warning letters the atlas holds for it, the scope of the
  483 data (from the metadata file the `citations` command writes) and FDA's caveat in FDA's words.
- Under each flag linked to a Form 483 observation (decision 0004), it says whether FDA cited the
  same observation (the same cite ID) at this plant, or only 21 CFR 211.192 more broadly, with the
  latest inspection's end date and ID; and in how many of the plant's warning letters 21 CFR
  211.192 heads a violation, with the latest letter's link.
- A plant with no history is never called clean. Red pen says "nothing in the atlas. That is not a
  clean record." and gives the scope.
- History joins on the plant's own FEI only (decision 0005).

## Why

- A QA head's first question about a weak investigation is "has FDA already cited us for this?".
  The atlas holds the answer, keyed by the same FDA cite IDs as the national counts.
- Naming the plant by FEI keeps identifying text out of the report. FEIs are public on FDA's own
  pages and API.
- Reading files keeps red pen offline and deterministic. The weekly atlas run keeps the files
  current on `atlas-data` (decision 0006).

## Example on real data (2026-11-06)

For FEI 3008461619 (Eugia Pharma Specialities Limited, Telangana), the synthetic report
`weak_human_error.md` gets: FDA cited the same observation, cite 2027 "Investigations of
discrepancies, failures" (21 CFR 211.192), on the 483s of 2 of its 2 inspections in the atlas,
the latest ending 2026-02-06; and 21 CFR 211.192 heads a violation in its warning letter of
2024-08-15.

## How to use it with the atlas-data branch

```bash
git fetch origin atlas-data
git worktree add ../atlas-data origin/atlas-data
uv run python -m p192.redpen report.md --fei 3008461619 --atlas ../atlas-data/india
```

## Limits

- The atlas covers drug inspections of Indian plants ending since 2021 that FDA's Data Dashboard
  includes, and the warning letters FDA's search finds for "India". In FDA's words: "Not all
  inspections and their associated citations are included in the database."
- Only the checks that rest on 21 CFR 211.192 get plant lines; RP004 and RP005 (ICH Q10) do not.

## Revisit when

- Red pen runs on a customer's real reports (a later phase). The plant's history should then be
  shown inside the secure environment that holds those reports, not from this repository.
