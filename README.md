# atlas-data

Public FDA data for Project 192's inspection atlas, written by the `atlas-weekly` workflow on
`main` (decision 0006). This branch is never merged into `main`, and it never holds customer data.

- `india/warning_letters.jsonl`: rows of FDA's warning-letter listing that its full-text search
  finds for "India".
- `india/warning_letter_facts.jsonl`: what the atlas extracts from each drug CGMP letter.
- `india/sites.jsonl`: one profile per plant (FEI), with its warning letters and, once FDA Data
  Dashboard credentials are set, its Form 483 inspections.
- `india/form483_citations.jsonl`: Form 483 citations from FDA's Data Dashboard API (only when
  the credentials are set).
- `india/letters/`: the letter pages as downloaded, with `index.json` (each page's URL and
  download time). Each weekly run puts them back into its cache, so no letter is downloaded twice.
- `runs/`: one log per run.

Read it from any session without switching branches:

```bash
git fetch origin atlas-data
git show origin/atlas-data:india/sites.jsonl | head
```

Seeded on 2026-11-06 from atlas run 42180018472 (branch `atlas/run-5`).
