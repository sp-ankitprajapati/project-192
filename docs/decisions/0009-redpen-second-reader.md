# 0009: An LLM second reader beside the red pen checklist

Date: 2026-12-25. Status: accepted.

## Context

Red pen v0 (decision 0003) is a deterministic checklist: regular expressions over the
report's paragraphs. It is explainable and repeatable, but it reads words, not meaning. It
misses paraphrases ("the technician made a mistake", "coached", "analysed again") and is
fooled by negations ("other batches were not evaluated") and by wording it does not know
("we will monitor the next 30 batches").

## Decision

Add a second reader, `p192.redpen.second_reader`, that asks a language model the same seven
questions (RP001 to RP007) and keeps an answer only when its evidence checks out:

- known check ids only;
- "something is wrong here" checks (RP001, RP004, RP006) must cite a paragraph and quote it;
  the quote is matched against the report text (whitespace and case normalised) and the
  finding is dropped if it is not there;
- "something is missing" checks (RP002, RP003, RP005, RP007) cite nothing;
- every dropped item is counted and shown, so the evaluation reports how often the model strays.

The checklist stays the primary output. Second-reader findings are shown separately, labelled
as suggestions for a qualified reviewer, never as findings or quality decisions (see the
domain note on FDA's April 2026 warning letter about unreviewed AI output, and the EU draft
Annex 22).

Calls use the Anthropic Messages API through the standard library, temperature 0, with the key
in `P192_ANTHROPIC_API_KEY` and the model in `P192_MODEL` (default `claude-haiku-4-5`).
Replies are cached by prompt version, model and prompt, so a report is never sent twice.
Reports must be de-identified, because they leave the codespace.

## Evaluation

`python -m p192.redpen.evaluate` scores the checklist, the second reader and their union on 16
synthetic labelled reports in `tests/fixtures/synthetic/eval/` (16 expected flags). The set was
written by us with deliberate paraphrases, negations and near-misses, so it measures robustness
to wording, not accuracy on real plant reports. The `redpen-eval` workflow runs it with the
model on GitHub Actions (push a branch `eval/run-<n>`) and commits the report and raw replies
to `docs/runs/`.

Results, 2026-12-25 (eval run 51795612063, second reader `gemini-flash-lite-latest`; report
in `docs/runs/redpen-eval-51795612063.md`):

| System | Precision | Recall | F1 | TP | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| checklist | 73% | 69% | 0.71 | 11 | 4 | 5 |
| second reader | 100% | 81% | 0.90 | 13 | 0 | 3 |
| checklist + second reader | 80% | 100% | 0.89 | 16 | 4 | 0 |

The second reader caught every paraphrase and negation the checklist missed (RP001, RP002,
RP004, RP006) and raised no false flags; no item was dropped by validation. It missed two
"no CAPA at all" cases (RP007) and one missing conclusion (RP003), which the checklist caught.
The two are complementary: rules for absences, the model for meaning.

## Consequences

- The union raises recall but inherits the checklist's false flags; a reviewer sees both lists.
- The labels are ours. Before quoting results to a customer, have a QA professional label a
  fresh set, ideally from real de-identified reports under a data agreement.
