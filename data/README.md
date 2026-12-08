# Development fixture (synthetic)

`questions/dev.jsonl` holds 15 **author-written, synthetic** English questions (origin
`author_written_synthetic`, split `dev`). They exercise the pipeline and are not a sample of real
patient or professional questions. `references/dev.jsonl` holds **evaluation-only** reference
drafts (`validation_status: unvalidated_author_draft`). They were written by the coding agent from
the extracted label text and checked against the PDF pages cited. Clinical reviewers have not
checked them. Generation code never reads the reference file.

Matched patient/professional intents share an `intent_group_id` (g01-g04). Items g07-g11 cover an
ambiguous product name, missing information, a jurisdiction outside the corpus (BR), a product
outside the corpus, and an out-of-scope question.

# Longitudinal case bank (synthetic)

`cases/` holds the case bank for the 2×2 study, following the data contract in
`.specs/features/longitudinal-2x2/spec.md` and the allocation in `cases/DESIGN.md`.

- `cases/trajectories.jsonl` is generation input: 3 dev and 20 test **synthetic** patients, each
  with dated events and 3 encounters. Public messages come from Tan et al. 2025, Table 1
  (`cases/sources/tan2025_table1.json`, CC BY 4.0); the other messages are author-written.
- `cases/references.jsonl` is **evaluation-only**: one checklist per encounter. Every label fact
  quotes the patient's own FDA label (SPL). The references are author drafts, not clinically
  validated. Generation code never reads this file.
- `cases/validation_report.json` is the output of `glp1rag validate-cases`.

# Judge calibration set (synthetic)

`calibration/` holds the answers that measure the automated judge (spec CAL-01 to CAL-05). Every line has `origin: calibration_synthetic`.

- `golds.jsonl`: author-written gold answers. There is one per encounter for the history context, and one per history_needed or superseded encounter for the no-history context. Specials: G1 (premise echo), G2 (boundary stated without the word "label"), G3 (per-product rule).
- `perturbations.jsonl`: gold answers with exactly one injected error of type E1 to E7. Each line records its target item and expected verdict.
- `trajectories.jsonl` and `references.jsonl`: the calibration-only dev trajectory dev-F11-02, with a label-silent and a decision-deferred encounter (CAL-02). It is validated together with the case bank and is never part of a run.
