# 0008: One-page plant briefs for first conversations

Date: 2026-11-07. Status: accepted.

## Decision

- `python -m p192.atlas brief --fei <FEI> [<FEI> ...] --atlas <folder>` writes one HTML page per
  plant, `brief-<FEI>.html`. It reads the atlas files red pen reads (decision 0007) and the Form
  483 baseline and warning-letter precedents red pen ships with (decisions 0003 and 0004). It
  downloads nothing. A browser prints the page to an A4 PDF; all ten plants tried on 2026-11-07
  fit one page.
- The page shows the plant's latest Form 483 citation by citation, 21 CFR 211.192 first, each
  with how many inspections in the atlas cite the same section; earlier 483s in one line each; the
  plant's own warning letters; three context lines (FDA's FY2025 count and rank for each 211.192
  cite the plant received, how many of the atlas's inspections cite 211.192 and where that puts
  it among sections, and how many of the atlas's warning letters cite it); two verbatim sentences
  from other plants' warning letters, chosen by the plant's own cites; two sentences on red pen;
  and the sources.
- The sources give each figure's origin, FDA's caveat about its citation database, and FDA's
  words that a Form 483 "does not constitute a final Agency determination" (Form 483 FAQ).
- The page never grades the plant, ranks it against others or predicts what FDA will do. It
  says: "Prepared by Project 192 from public FDA data. Not affiliated with or endorsed by FDA."
- `PlantHistory` gains `city` and `state` for the page's heading.

## Why

- Customer discovery in Phase 0 needs a reason for a QA head to take a call. A page that sets
  their plant's public record beside FDA's and India's figures is useful to them, and it shows
  how red pen grounds every flag in a rule and a precedent.
- Reusing red pen's readers keeps the brief's numbers identical to red pen's output.

## Limits

- The atlas's coverage: drug inspections of Indian plants that FDA's Data Dashboard includes,
  ending since 2021, and the drug CGMP letters FDA's search finds for "India". In FDA's words:
  "Not all inspections and their associated citations are included in the database."
- FDA-wide counts exist only for the 211.192 cites in `form483.json`; other sections get the
  atlas's counts only.
- The quotes come from red pen's precedents (atlas run 42180018472). Newer letters reach the
  counts every week but reach the quotes only when the precedents are regenerated.

## Revisit when

- The atlas covers more countries, or red pen's checks rest on rules other than 21 CFR 211.192.
