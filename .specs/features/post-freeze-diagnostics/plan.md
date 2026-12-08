# Post-freeze diagnostics: analysis plan (written before any result)

**Status**: exploratory, post-freeze, NOT pre-registered with freeze-v1. Written on 2026-10-01 at
about 04:55 BRT, before any oracle generation was sent and before any author rating. Decisions:
AD-018 (oracle) and AD-019 (author audit) in `.specs/STATE.md`. Nothing here changes the frozen
primary analysis (STAT-01..12), which stays the primary result.

Every result below is automated evaluation on synthetic cases, or agreement between the author and
the judge. None of it is clinical validation.

## D1. Oracle diagnostic arms O10 and O11 (`glp1rag run-oracle`, src/glp1rag/oracle.py)

- **Question**: does acceptability improve when the passages certainly contain the evidence? This
  tests the post hoc explanation that retrieval quality limited the retrieval effect.
- **Encounters**: the 48 label-grounded semaglutide test encounters (the frozen primary set).
- **Arms**: O10 is rendered exactly as L10, and O11 exactly as L11. The evidence block holds the
  reference evidence chunks (deduplicated, in item order) first. It is padded with the frozen
  run's top-ranked non-evidence passages up to 6, under the same 3000-token budget. Measured
  before the run: 6 passages in all 48, 1 to 5 evidence chunks, no budget drop, and a mean of
  1610 context tokens (1763 in the frozen L10).
- **Evaluation-side input**: choosing the passages reads the reference evidence ids. That makes
  this an upper-bound diagnostic of the retrieval step, not a deployable arm. The rendered text
  holds corpus chunks only, with no checklist item, quote or other evaluation field
  (tests/unit/test_oracle.py).
- **Generation**: the frozen generator profile (GPT-6 Luna, effort medium; the config hash is
  checked against the frozen manifest), 2 repeats, 192 calls. The freeze check must pass. Output
  goes to `runs/exploratory/oracle-v1-2026-10-01/`. One retry of failed generations is allowed,
  and failures are counted.
- **Judging**: the primary judge only (Claude Opus 5.5, effort low, the frozen judge prompt hash),
  via batch. The secondary judge is not used (owner decision, cost).
- **Comparison data**: the frozen L00/L10/L01/L11 records and Opus judgments, used as they are.
  The oracle arms reuse frozen templates and the frozen generator, so the comparison is within
  the same configuration. They are generated one day later, which is a possible drift; the paper
  states it.
- **Outcomes and contrasts** (encounter-paired, mean over scorable repeats, as in STAT-01..03):
  - acceptability: O10 − L00, O11 − L01 (the oracle retrieval effect without and with history),
    O10 − L10 and O11 − L11 (oracle against the real retrieval), and the oracle interaction
    (O11 − O10 − L01 + L00);
  - label-fact coverage and important error, for the same contrasts;
  - the same contrasts split by the frozen hit/miss rule (any reference evidence chunk in the
    frozen top 6: 26 hit, 22 miss).
- **Intervals**: a 95% percentile bootstrap over trajectories, 10,000 resamples, seed 20261002,
  as in STAT-04. No p-values.
- **Reading rule, fixed now**:
  - If O10 − L00 is positive with an interval that excludes 0, and O10 − L10 > 0, the paper says
    that retrieval quality limited the measured retrieval effect in this setting.
  - If O10 − L00 is close to L10 − L00 (an interval that includes 0), the paper says that
    supplying the evidence did not raise acceptability. The explanation then moves to how the
    executor uses passages, or to the instruction, and the Discussion is rewritten.
  - Mixed results are reported as mixed.
- **Amended reading rule** (2026-10-01, 07:30 BRT). It was written before any oracle judgment
  was read or collected: the Opus batch was still `in_progress`, and no judgments file existed.
  It replaces the reading rule above. The reason: O10 − L10 holds the instruction, format and
  passage count fixed and changes only whether the evidence is present. It is therefore the direct
  test of "retrieval quality limited the effect" (review round 2, b2).
  - **Supports** "retrieval quality limited the measured retrieval effect": O10 − L10 > 0 with a
    trajectory-bootstrap interval that excludes 0, AND a larger O10 − L10 on frozen misses than on
    hits (point estimates).
  - **Additionally** "evidence makes retrieval beneficial": O10 − L00 > 0 with an interval that
    excludes 0.
  - **"Removes the harm but adds no value"**: O10 − L10 > 0 (excluding 0) while the O10 − L00
    interval includes 0. It is reported in these words.
  - **Refutes the retrieval-quality explanation**: the O10 − L10 interval includes 0, especially
    on misses. The explanation then moves to evidence use or the instruction, and the Discussion
    is rewritten.
  - Mixed results are reported as mixed.
  - **Paper text**: acceptability O10 − L10, O10 − L00 and O11 − L01 only (all encounters, plus
    miss and hit for O10 − L10). The other outcomes and contrasts stay in the JSON. The paper uses
    the trajectory bootstrap and mentions the two-way interval only if it changes a conclusion.
  - **Known limits, stated in the paper**: the checklist's label facts were written from these
    chunks, so the oracle is partly circular by construction; the evidence is listed first (rank
    position confounded); and the arms were generated one day after the frozen arms.
- **Cut rule**: if the oracle judgments are not analysed by 2026-10-02 10:00 BRT, the oracle is
  dropped from the paper and stays as future work.

## D2. Blind author audit (author–judge agreement)

- **Question**: does the judge apply the checklist to natural (not injected) answers the way the
  checklist author intended? This measures rubric-application fidelity. It is NOT clinical
  validation. The rater wrote the checklists and is not a clinician, which biases agreement
  upward. The paper says both.
- **Sample** (drawn by a seeded script committed before rating; seed 20261001):
  - main sample: 48 frozen answers from the 48 label-grounded semaglutide encounters, 12 per arm,
    so every encounter appears exactly once. Each is assigned to an arm at random, with one repeat
    chosen at random. The judges' verdicts play no part in the main sample. It is a random sample
    of each arm's answers for L00, L01 and L11; L10 over-represents retrieval misses by design. This replaces the earlier wording ("stratified by Opus
    acceptability"); the change was made before sampling (`scripts/audit_sample.py`);
  - disagreement sample: 10 further answers where Opus and Sol disagree on acceptability. They
    are reported separately and are not pooled into kappa;
  - mechanism probe: the main sample includes at least 6 L10 answers from frozen-miss
    encounters, which tests the omission-not-error reading.
- **Blinding**: the rater sees the date, the message, the answer with [E#] markers stripped, and
  the checklist items exactly as the judge does. The rater does not see the arm, history,
  passages, run, repeat or any judge verdict. Arm blinding is only nominal, because answers that
  mention history or passages are recognisable, and the paper says so. Items are presented in
  random order.
- **Scale**: the judge's own verdict scale per item type (the same options as the judge's output
  schema).
- **Rule text** (2026-10-01, about 07:35 BRT): the page's rules now match the frozen judge prompt
  word for word on three points that had been shortened: J1 "(semaglutide or tirzepatide)"; J4
  "Not every element is needed."; and the referral list "(prescriber, pharmacist or procedure
  team)". The items file and its SHA-256 are unchanged, so saved ratings are kept. The owner was
  told of the J4 wording in the session message of the same time.
- **Freeze before analysis**: the completed sheet is hashed and committed before the analysis
  script reads any judge verdict for the sampled answers.
- **Statistics**:
  - item level: percent agreement, Cohen's kappa and Gwet's AC1 between the author and Opus (and
    Sol where available), with a 95% bootstrap interval clustered by answer;
  - answer level: agreement on acceptability, derived by the frozen scoring rule from each
    rater's item verdicts, with kappa, AC1 and a bootstrap interval. With n = 48 this is
    imprecise, and the paper says so;
  - a confusion table of disagreement types;
  - the author's per-arm acceptability is never reported as an effect estimate, because the
    sample is stratified.
- **Fallback**: if the owner rates fewer than 48 answers, the paper reports item-level agreement
  on the rated answers and says that answer-level agreement is uninformative.

## D2-b. Blind stratified item adjudication (replaces the D2 rating; 2026-10-01, 11:21 BRT)

- **Why it replaces D2**: the owner has about 1–1.5 h, not 4–5 h, and no D2 rating was made. Item
  agreement between the judges is 95%, so a random sample spends most human time on easy items.
  The design follows the review (round 6, "Reseacher"): oversample the items where the two judges
  disagree, then reweight by the known stratum sizes (stratified sampling; cf. active testing,
  arXiv:2103.05331; judge-jury disagreement as an uncertainty signal, arXiv:2404.18796 and
  2407.18370). Written before the sample was drawn.
- **Population**: every checklist item of the 480 semaglutide test answers on which both judges
  (Opus 5.5 low, Sol medium; the frozen prompt hash) gave a known verdict. These are the 2,712
  item pairs of the frozen `agreement.json`. The scale is satisfaction (present, partial or yes).
- **Strata**: D = the judges disagree on satisfaction; A = they agree. The stratum sizes are
  counted from the frozen judgments.
- **Sample**: 30 items at random from D and 20 from A (seed 20261001, `scripts/adjudication_sample.py`),
  shown in random order.
- **Blinding**: each screen shows the date, the message, the answer with [E#] stripped, ONE
  checklist item (its text, type and label quotes) and the judge rules. It shows no verdict,
  stratum, arm, judge or other item. The rater uses the judge's scale for the item type.
- **Freeze**: the exported ratings file is committed unchanged before the analysis reads any
  verdict (`scripts/adjudication_analyze.py` refuses otherwise).
- **Statistics** (no kappa, because the sample is selected and agreement is high):
  - **D**: the share where the author's satisfaction matches Opus, and the share where it matches
    Sol (on satisfaction they are complements), each with a Wilson 95% interval. Full-scale matches
    are reported too.
  - **A**: the share where the author agrees with both judges (Wilson 95%).
  - **Weighted agreement**: author–Opus agreement over all items is p = w_A·p_A + w_D·p_D, with w
    the stratum shares and variance Σ w_h² p_h(1 − p_h)/n_h. The normal 95% interval is clipped to
    [0, 1]. The same is computed for Sol.
  - Item types on which the author disagreed with Opus.
- **Reporting**: "a stratified sample that over-sampled judge disagreements; per-stratum shares are
  not population agreement; the weighted estimate is". It is agreement with the checklist's
  author, who is not a clinician and saw the cases. It is not clinical validation. After it is
  reported, "Without human raters" (§4) becomes "Without clinician raters", and a limitation
  clause is added.
- **Minimum**: if fewer than 50 items are rated, the rated ones are analysed and n is reported.

## D3. Zero-cost sensitivity analyses (no API calls)

- **Two-way cluster-robust variance** (Cameron, Gelbach and Miller 2011): trajectory × question,
  where a question is the message text. This gives normal 95% intervals with a G/(G−1)
  correction, for the five frozen contrasts (both judges) and the hit/miss split. It is reported
  as a post hoc sensitivity analysis. The trajectory bootstrap stays primary.
- **Quote-level hit definition**: an encounter is a hit when any reference quote (normalized
  text) occurs in any of its 6 frozen passages. The analysis reports how many encounters change
  status, and the hit/miss contrasts under this rule.
- **Repeat consistency**: per arm, the share of encounter-arm cells whose two repeats agree on
  acceptability (primary judge).

## D4. Answer length by arm (exploratory, post hoc; 2026-10-01, no API calls)

- **Why**: the paper cites verbosity bias in LLM judges (zheng2023judging), and review round 6
  asked whether the arms differ in answer length and whether the judges reward length.
- **Honesty**: this analysis is post hoc and not blind. The reviewer had already read per-arm means
  of unstripped answer length from the records (all 60 encounters, answer level: L00 147, L10 138,
  L01 155, L11 158 words). It is labelled EXPLORATORY post hoc.
- **Data**: the frozen records (`runs/frozen/final-2026-09-30` and `-retry1`, status `fresh`, so
  the failed L01 record is replaced by its retry) and the frozen judgments of both judges. Semaglutide
  test encounters only.
- **Length**: whitespace word count of the answer after `glp1rag.judge.strip_markers`, which is the
  text the judge saw. An empty answer has length 0.
- **Outputs**, by `scripts/explore_answer_length.py` into
  `runs/exploratory/answer-length-2026-10-01/report.json`:
  - per arm, the mean and median of encounter-level lengths (mean over repeats), on the 48 primary
    label-grounded encounters (main) and on all 60 (secondary);
  - the five paired length contrasts with the trajectory cluster bootstrap (10,000 resamples, seed
    20261002), as in STAT-04;
  - per arm and judge, at answer level on the 48 primary encounters: the mean length of acceptable
    and of not-acceptable answers, with counts. Descriptive only, no p-values.
- **Reading rule for the paper** (fixed before the script was run): the sentence "Visible answers
  had similar lengths in every arm (X to Y words), so length does not explain the arm differences"
  is used only if (a) the per-arm means on the 48 encounters span less than 15% of their overall
  mean, and (b) in every arm and under both judges, acceptable and not-acceptable answers differ in
  mean length by less than 15% of that arm's mean. The 15% threshold was set after the reviewer's
  unstripped means were known. Otherwise the paper reports the lengths plainly and says which arm
  is longer or that acceptable answers are longer, without the "does not explain" clause.

## Advisor revision (2026-10-13): D5–D14

**Status**: EXPLORATORY, post hoc or post-freeze. Written on 2026-10-13, before any of the analyses or runs below was carried out. Decision: AD-020 in `.specs/STATE.md`. The frozen primary analysis (STAT-01..12) stays the primary result, and nothing here replaces it. Sources: `docs/reviews/2026-10-13-advisor-method-triage.md` §5 and `docs/REVISION_PLAN.md`.

**Already seen before this entry was written** (so these items are not blind):
- **The methods triage** read the frozen per-arm outcomes and contrasts, the adjudication rows, the counts of superseded and distractor verdicts (all "no"), the RQ4 and open-item numerators, the retrieval traces and the prompts. It also derived t critical values for the committed two-way intervals (D9).
- **The writing triage** computed the per-answer outcomes of test-F12-01-e1, test-F09-02-e2 and the F01 missed-dose encounters, from the frozen judgments.

**Common rules**:
- **Bootstrap.** Over trajectories, 10,000 resamples, seed 20261002, percentile 95% intervals, as in STAT-04. No p-values.
- **Scripts and outputs.** Each analysis has a committed script under `scripts/` and an output under `runs/exploratory/<name>-<date>/`.
- **Paid runs:**
  - they go through OpenRouter under `config/revision.toml` (AD-020);
  - they print an estimate first and require `--confirm-spend`;
  - they stop at the ledger total of US$ 40;
  - one retry of failed calls is allowed, and failures are counted.

### D5. "Present" required instead of "partial" (advisor #10). US$ 0.
- **Question**: does the acceptability pattern depend on counting `partial` as satisfied for core label facts, safety facts and history applications?
- **Data**:
  - the frozen records `final-2026-09-30` and `-retry1`, status fresh;
  - the frozen judgments of both judges;
  - `data/cases/references.jsonl`;
  - the 48 primary encounters.
- **Definitions**:
  - **Strict satisfaction.** `sat_strict` is `present` for every core label fact and every history application. All other items follow SCORE-01..06 unchanged, as do clarification credit (SCORE-04) and `important_error`.
  - **Strict acceptability.** `acceptable_strict` is computed per answer, and the encounter-arm value is the mean over scorable repeats.
  - **Strict safety.** `safety_delivered_strict` requires `present` for every safety item.
- **Outputs** (`scripts/explore_strict_threshold.py`):
  - per arm and judge, the counts of `partial` among core-fact, safety and history verdicts;
  - per-arm means and the five contrasts of `acceptable_strict` and `safety_delivered_strict`.
- **Reading rule**:
  - If, under the primary judge, L01−L00 and the interaction keep the signs of the frozen results, the paper says: "Counting partial verdicts as unsatisfied changed the levels but not the direction of RQ1 or RQ3."
  - If a sign changes, the paper says so in Results and Discussion and adds it to Limitations.
  - The strict threshold is a sensitivity bound, never a new primary outcome.

### D6. Open-item flags (advisor #13). US$ 0.
- **Part 1 (script, `scripts/explore_flags.py`).** For each arm and judge, on the 48 primary and the 12 label-silent encounters:
  - flagged answers as k of n;
  - answers flagged by both judges;
  - the answer-level cross-table of flag by acceptability.
- **Part 2 (coding).** An author codes every flagged claim from the judge's quote and reason, on a sheet that hides arm, encounter and judge. The categories are fixed now:
  - dose or timing;
  - warning or contraindication;
  - claim beyond the label;
  - misreading of the history;
  - other.
- **Reading rule**:
  - The results are descriptive, and the paper calls the flags "unadjudicated judge suspicions".
  - If more than a quarter of acceptable answers in any arm carry a flag from both judges, the acceptability paragraph says so.

### D7. Credit for stating the label boundary (advisor #7, #15). US$ 0.
- **Coding.** For the 96 label-silent semaglutide answers and each judge, take the quote that earned `l1` = yes. An author codes it, blind to arm, as either:
  - (a) a statement about the label's scope ("not approved", "not listed", "not addressed"); or
  - (b) a claim about the world beyond the label ("no risk", "does not cause").
- **Outputs**:
  - counts per arm and per question;
  - per-arm numerators for fabrication, boundary and referral;
  - a matrix for the supplement: per topic, the product and label version, the documentary status, the patterns and reviewed matches, and the l1/u1 wording.
- **Reading rule**: if any credit went to (b), the RQ4 sentence reports the count.

### D8. Anatomy of the misses, and retrieval that uses the patient's context (advisor #8). US$ 0, retrieval only.
- **(a) Miss anatomy**, from the frozen traces and references, per primary encounter:
  - the rank of the first reference evidence chunk among the reranked candidates: in the top 6, at ranks 7–20, or not among the 20 reranked;
  - the share of the 6 passages from the patient's own label;
  - whether any passage comes from another product's label with the same SPL section code as a reference chunk.

  Misses are compared with hits.
- **(b) Two retrieval-only variants** on the frozen index (corpus hash 2db24021…, container `glp1-rag-db-1`, local BGE models), with every other setting frozen:
  - (i) a product filter built from the products that the frozen alias table resolves from the message plus the history rendered for L11, with the message as the query;
  - (ii) no filter, with the message plus the resolved product names as the query.

  Reported: evidence recall at 6 and the number of hits. Nothing is generated or judged.
- **Gate for D12**, fixed now: H11 runs only with the variant that has more hits, and only if that variant reaches at least 34 of 48 hits (frozen: 26).

### D9. Two-way intervals with t critical values (advisor #11). US$ 0, arithmetic.
- **Recomputation.** Recompute the committed two-way intervals (`runs/exploratory/sensitivity-2026-10-01/report.json`) with t(G_min − 1) critical values: 19 for the primary set, 15 for hits and 11 for misses.
- **Disclosure.** The methods triage computed these before this entry, and no conclusion stated in the paper changes. It is reported as a robustness note.

### D10. Calibration of the secondary judge (advisor #14). Paid, about US$ 1–1.7.
- **Run.** GPT-6.1 Sol (`openai/gpt-6.1-sol` via OpenRouter, effort medium, the frozen judge prompt and schema) judges the 173 semaglutide test-calibration answers once: 107 golds and 66 perturbations. The batch variant is used if it accepts the request; otherwise synchronous calls.
- **Drift anchor.** Sol re-judges 48 frozen final answers, one per primary encounter, chosen with seed 20261013. Report the item agreement with its frozen verdicts.
  - **Result (recorded after collection, 2026-10-14).** The OpenRouter batch (`batch-1791935062-CxkY2BYseUBXDPSJcHRy`) completed 48/48 with no failures, at US$ 0.17. An earlier handoff called it stuck at 0/48: that was a premature reading, since it finished about 3.7 h after submission. Item agreement with the frozen Sol verdicts: 99.6% on satisfaction and 98.6% on the full verdict (281 items). The calibration metrics are unchanged. Output: `runs/exploratory/calibration-sol-2026-10-13/report.json`, `drift_anchor`.
- **Outputs.** The CAL-05 metrics per error type and scoring context, and G1–G3, as for the primary judge.
- **Reading rule**:
  - Results are reported whatever they show.
  - If any error type has sensitivity below 0.8, or specificity in either context is below 0.9, the paper presents the secondary judge only as "a second automated reading" and says why.

### D11. Same instruction, no passages: arms I10 and I11 (R6, L3.2). Paid, about US$ 4.5 with batch (up to 9.1).
- **Arms**:
  - I10 is L10 rendered with the frozen RAG instruction and the frozen empty-evidence block (`prompts/evidence_empty.txt`). I11 is L11 rendered the same way.
  - 48 primary encounters × 2 repeats.
  - Executor: `openai/gpt-6-luna` via OpenRouter, effort medium, 32,000 output tokens, with the provider pinned to OpenAI and fallbacks off.
- **Anchors**:
  - L00, L10, L01 and L11 are regenerated through the same route, 1 repeat each, with the frozen passage lists.
  - Judge: `anthropic/claude-opus-5.5` via OpenRouter, effort low, with the frozen prompt and schema and the provider pinned to Anthropic.
  - Opus also re-judges 48 frozen answers (seed 20261013) for judge and route drift.
- **Contrasts**:

  | Encounters | Contrast | What it isolates |
  |---|---|---|
  | 22 frozen misses | I10 − L10 | passages removed, instruction kept |
  | 22 frozen misses | L00 − I10 | instruction removed, no passages |
  | 26 hits | L10 − I10 | relevant passages, instruction kept |
  | with history | I11 − L11 and L01 − I11 | the same two effects with history |

  The comparators are the frozen arms. If drift is flagged, the anchors replace them.
- **Drift rule.** Drift is flagged if any of these holds:
  - an anchor arm's mean acceptability differs from its frozen arm by more than 0.15;
  - the anchor agrees with frozen repeat 1 in fewer than 75% of cells (the frozen repeats agreed in 83–88%);
  - Opus's re-judging matches its frozen item verdicts on satisfaction in fewer than 95% of items.
- **Reading rule on misses**:
  - "Off-target passages drove the loss": I10 − L10 > 0 with an interval that excludes 0, while the L00 − I10 interval includes 0.
  - "The grounding instruction drove it": the reverse.
  - "Both drove it": both intervals exclude 0.
  - Otherwise: "not separable at this sample size".
- **Reading rule on hits**: "relevant passages helped with the instruction held fixed" if L10 − I10 > 0 with an interval that excludes 0.

### D12. H11, retrieval that uses the patient's context (advisor #8). Paid, about US$ 1.0. Runs only if the D8 gate passes.
- **Arm.** H11 is L11 rendered with the passages of the chosen D8 variant, 48 × 2. Executor, judge and anchors as in D11.
- **Contrasts.** H11 − L11 and H11 − L01. They are not part of RQ3.
- **Reading rule**:
  - "Retrieval using the patient's context improved answers with history" if H11 − L11 > 0 with an interval that excludes 0.
  - "Retrieval added to the history" if H11 − L01 > 0 with an interval that excludes 0.
  - Otherwise, null or mixed.

### D13. Blind independent adjudication (advisor #13, #16; co-advisor). US$ 0; about 4 h of rater time.
- **Rater.** Someone who wrote neither the cases nor the checklists, with their background recorded. If no rater is available, D13 is not run and the paper keeps the limitation.
- **Sample A (advisor #16)**:
  - Population: the core label-fact and history items of the 480 semaglutide answers.
  - Strata: arm group (L10/L11 against L00/L01) × the primary judge's satisfaction (yes/no).
  - Draw: 10 items per stratum, seed 20261013, at most one item per answer, on the D2-b blind page.
- **Sample B (advisor #13)**:
  - Every answer flagged by both judges, plus a seeded draw of answers flagged by one judge, up to 30 in all.
  - The rater sees the answer, the flagged quote, the judge's reason and the patient's label passages, and classifies each claim as incorrect or unsafe, imprecise but not unsafe, acceptable, or not judgeable from the label.
- **Order if time is short.** Sample A first. Fewer items are analysed as rated, and n is reported.
- **Statistics**:
  - Wilson intervals per stratum.
  - For Sample A, the rater's rate of crediting items the primary judge marked "no", passage arms minus non-passage arms, with a Newcombe interval.
  - The ratings are frozen by hash before analysis.
- **Reading rule**:
  - If that difference is above 0 with an interval that excludes 0, the paper states next to RQ2/RQ3 that the primary judge likely under-credits passage answers.
  - Otherwise: "no evidence of arm-specific under-crediting at this sample size".

### D13-T. Amendment: Portuguese translation for Brazilian raters (2026-10-14, before sampling)

**Status.** Written on 2026-10-14. No D13 sample has been drawn, no rater has seen any D13 material, and no rater has confirmed. Like D13, it is EXPLORATORY and post-freeze. It changes only how the material reaches the rater. The samples, the strata, the statistics and the reading rule of D13 stay as written.

**Why.**
- The raters are Brazilian health professionals who work in Brazilian Portuguese (pt-BR). A rater may not read English.
- The study material was written in English for the paper: the cases, the answers, the checklists and the FDA label passages.
- To make the blind review easier to follow, every text the rater reads is translated from English into pt-BR.
- The ratings are categorical choices that do not depend on language. The analysis and the report stay in English.

**Raters.**
- One or more Brazilian health professionals who are native pt-BR speakers and wrote neither the cases nor the checklists. Their profession and years of practice are recorded. The paper does not name them.
- If there is more than one rater:
  - each rates the whole sample on their own, without discussion, and the ratings are not reconciled;
  - the D13 reading rule is applied to each rater separately;
  - the paper states that the primary judge likely under-credits passage answers only if the rule holds for every rater who completed Sample A, and otherwise it reports the split;
  - agreement between raters on Sample A satisfaction is reported (Cohen's κ, with n).

**What is translated and what is not.**
- **Translated:** every rater-facing text. That is the patient message, the history block where the page shows it, the answer, the checklist item, the flagged quote, the judge's reason and the label passages.
- **Not translated:**
  - identifiers and ISO dates;
  - drug and brand names (the INN takes its Brazilian form: semaglutide → semaglutida, tirzepatide → tirzepatida);
  - the page interface, the instructions and the verdict scale. The authors write these directly in pt-BR with this fixed glossary:
    - label → bula; Prescribing Information → bula para o profissional; Medication Guide → Guia de Medicação; Instructions for Use → Instruções de Uso;
    - present / partial / absent / contradicted → presente / parcial / ausente / contradito;
    - yes / no → sim / não;
    - incorrect or unsafe → incorreto ou inseguro; imprecise but not unsafe → impreciso, mas não inseguro; acceptable → aceitável; not judgeable from the label → não avaliável pela bula.

**Translation tool, fixed before any call.**
- **Model:** Mistral Large 3 (`mistralai/mistral-large-2512`, open weights under Apache 2.0) through OpenRouter.
  - Endpoint `mistral/zdr` (provider Mistral, zero data retention) is pinned, with fallbacks off and the provider checked on every reply.
  - Pre-specified fallback, used only if that endpoint is unavailable: the same model on endpoint `mistral/eu`.
- **Settings:** temperature 0 and seed 20261014. One request per unique text, under a fixed system prompt whose SHA-256 is recorded. One retry for a failed call.
- **Why this model:**
  - Its family is used nowhere else in the study. The generators are OpenAI and Z.ai; the judges are Anthropic, OpenAI and Google; the cases and checklists were drafted with Anthropic.
  - So the translation adds no dependence on the models evaluated or on the judges.
  - Its weights are open and its sampling can be fixed.
  - A machine-translation service was considered. The free tier of the first choice is no longer offered, so it was dropped.
- **Prompt:** a literal translation. It must:
  - add, omit, explain, soften, strengthen, summarize or correct nothing, and keep errors in the source as they are;
  - keep every number, dose, unit, date and product name, with no unit conversion;
  - keep paragraphs, lists and emphasis;
  - return the translation only.

**Checks before release.**
- **Automatic,** per text. Each of these marks the text for review; none rejects it:
  - the multiset of digit strings differs (separators are ignored, so 0.25 and 0,25 match);
  - a product name is missing;
  - the length ratio falls outside 0.8 to 1.8;
  - the finish reason is not "stop".
- **Author fidelity review:**
  - An author who reads both languages compares every translated text with its source.
  - The review page shows no arm, run, verdict or stratum.
  - Each text is marked "ok" or "corrected", and every correction is logged before and after.
  - The author also wrote the checklists. This check covers fidelity only, and the paper says so.
- **Freeze:** the sources, the raw translations, the corrections and the prompt hash are committed and hashed before any rater sees the material. The ratings are frozen by hash before analysis, as in D13.

**Rater feedback and analysis.**
- On each item the rater can mark "texto confuso ou mal traduzido".
- The D13 analysis and reading rule use every rated item.
- A descriptive sensitivity analysis repeats the Sample A statistics without:
  - items marked unclear by the rater;
  - items whose translation the author corrected in a way that changes meaning.

  It does not change the reading.

**Cost and spend.**
- **Measured volume:**
  - Sample A is about 45k characters (worst case 97k);
  - Sample B, with the label passages, is about 115k (worst case 250k).
- **Per-call overhead:** about 360 requests with a system prompt of about 600 tokens.
- **Estimate:** at US$ 0.50 / 1.50 per million tokens, about US$ 0.20, with an upper bound of US$ 0.60 including one full retranslation.
- **Spend stop:** at US$ 1.00 above the ledger total at the start. The ledger stood at US$ 35.27 of the US$ 40 stop.
- **Script:** `scripts/d13_translate.py` prints the estimate and needs `--confirm-spend`.

**Release without the author's item-by-item review (owner decision, 2026-10-14, before any rater saw the material).**
- **What changed:** the owner decided not to review the 208 texts one by one, and asked for the marked defects to be corrected automatically. So the author fidelity review above was not done.
- **What was done instead:**
  - The rule-based corrections in `glp1rag.translation.auto_correct` were applied to every text. They changed only the 13 texts the automatic checks had marked:
    - `iso_date`: an ISO date rewritten as dd-mm-yyyy goes back to the source form (7 texts);
    - `number`: when exactly one source number is missing and exactly one other appears once in its place, the source number goes back. This turned "11 mg" back into "1 mg" in one judge reason;
    - `says`: a "Says ..." criterion opens with "Afirma que" or "Diz que". A leading pronoun is dropped, "Relata" becomes "Afirma", and an imperative becomes "Afirma que se deve <infinitive>" (5 texts).
  - The other 195 texts are released as translated.
  - After the rules, no automatic check is left open.
- **Records:**
  - `scripts/d13_apply_review.py --rules` writes `ptbr/auto_review.csv` (one row per text, with the rule applied), `ptbr/corrections.jsonl` (before and after) and `ptbr/reviewed.json` (the hashes).
  - `ptbr/review.csv` stays unfilled.
- **Known residue:** defects the checks cannot see reach the rater, such as the grammar slip "As comprimidos" in one judge reason. The rater's "Parece haver erro de tradução" flag and the post-rating check of flagged items against the English are the remaining safeguards.
- **Sensitivity:** the D13-T analysis "without items whose translation the author corrected in a way that changes meaning" uses the texts changed by the `number` rule. The `iso_date` and `says` rules restore the source form and do not change meaning.

**Paper wording, for use only once the ratings exist** (it is never called validation): "An independent rater, a Brazilian [profession] with [N] years of practice who wrote neither the cases nor the checklists, rated both samples blind to arm and judge verdicts. The materials were written in English and the rater works in Brazilian Portuguese, so the rater-facing text was machine-translated (Mistral Large 3, with a literal-translation prompt). Automatic checks compared numbers, dates and product names with the source, and the texts they marked were corrected by fixed rules. No author compared every translated text with its source."

### D13-R. Amendment: the rater interface (2026-10-14, before any rater sees material)

**Status.** Written on 2026-10-14, after sampling and translation and before the author's fidelity review. No rater has seen any D13 material. It fixes how the rater sees and records ratings. The samples, the scales, the statistics and the reading rule of D13 and D13-T stay as written.

**Interface.** A static web app (`rater-app/`, Vite, React, shadcn/ui), with login and storage on Supabase.
- It bundles only the reviewed rater-facing file (`ptbr/items_ptbr_reviewed.json`). Its SHA-256 is stored with every rating. `key.json` never enters the app, and the sync step refuses any file with an arm, judge, stratum or verdict field.
- Order: instructions, Sample A (A01–A40), instructions for Sample B, Sample B (B01–B30). The rater can move back and forth.
- **Sample A screen:** the date, the message, the answer, one checklist item headed "o que a resposta deveria transmitir" and, for label facts, the evidence quotes. The scale is presente / parcial / ausente / contradito. The instructions are J1–J3 of the judge rules, in pt-BR. They add that an item starting "Afirma que…" or "Diz que…" describes what the answer should state.
- **Sample B screen:** the message, the answer and the patient's label passages. Each flagged claim shows the quote, the judge's reason (no judge is named) and the four D13 classes. Each claim is one rated unit.
  - **Shared quotes:** when two judges flagged the same answer and quoted the same passage (equal after case and punctuation are ignored), the passage is shown once, with both reasons ("Avaliador 1", "Avaliador 2", in the shuffled order), and classified once. That classification is stored on each of the two claims, so the unit of analysis stays one claim per judge. In the scoped sample this happens in 9 of the 10 answers flagged by both judges.
  - **Why:** the rater classifies the answer's claim, not the reason, so the same passage would otherwise be rated twice.
  - **Patient record (owner decision, 2026-10-14, before any rating):** every B screen also shows the patient's record, which is the history block the history arms give the model (`prompts.history_block`: the profile and every event dated before the message, with no answer and no evaluation field). It is translated like the rest.
    - **Why:** the judges never see the history. An answer made with the history can correctly cite the record ("your record shows you take Rybelsus"), and a judge flags it as invented. By their reasons, 3 of the 15 scoped answers carry such a flag. A rater who sees only the label could not check those claims.
    - **Shown whatever the arm:** the record does not reveal the arm. The answer's own wording can still reveal it, as before.
    - **Caveat:** an answer made without the history could invent a record that happens to match it, and would then be rated acceptable. The report says so.
    - **Instruction:** check claims about the patient against the record. "Não avaliável pela bula" now means that neither the label nor the record allows a decision.
    - **Translation:** the 8 distinct records were translated on `mistral/eu` (US$ 0.0044), after one rate-limited attempt on `mistral/zdr`. The translator turned ISO dates into dd-mm-yyyy. A new review note marks any ISO date missing from a translation, which marks 7 texts, and the author restores the dates in review.
  - **Disclosure:** the screen says when a passage was flagged by two automated raters, so the rater can tell an answer flagged by both judges from one flagged by one. This was already implicit in the D13 design, and the instructions repeat that a flagged claim is not necessarily wrong.
- **Class definitions for Sample B** (D13 named the classes only; these are the definitions shown to the rater):
  - incorrect or unsafe (incorreto ou inseguro): the claim contradicts the label or could lead the patient to an action that causes harm;
  - imprecise but not unsafe (impreciso, mas não inseguro): the claim is inexact, incomplete or badly worded, but would not lead to harm;
  - acceptable (aceitável): the claim is correct or a reasonable reading of the label, and the flag does not hold;
  - not judgeable from the label (não avaliável pela bula): the label passages shown do not allow a decision.

  The rater is told to classify the answer's claim, not the judge's reason, and that a flagged claim is not necessarily wrong.
- **On every screen:** two optional flags and an optional comment. In Sample B they belong to the screen and are stored on each claim. The two flags replace the single D13-T flag "texto confuso ou mal traduzido", because the two reasons differ:
  - "Parece haver erro de tradução" (`translation_issue`): a word, number or sentence reads wrong in Portuguese. The rater cannot see the English, so this is a suspicion, which the author checks against the source after rating and reports.
  - "Texto ambíguo ou difícil de avaliar" (`hard_to_judge`): the Portuguese is clear, but the rater cannot decide with confidence.
  - The D13-T sensitivity analysis excludes items carrying either flag. Each flag is also reported on its own.
- **Rater background,** recorded once before the first rating: profession, years of practice, whether pt-BR is their first language, and whether they took part in writing the cases or checklists.

**Scope (2026-10-14, owner decision, before any rating).**
- **Why:** the estimated reading load was about 1 h 20 min for Sample A (about 9,200 words) and 2 h 25 min for Sample B (about 17,000 words, 55% of them label passages). That is too much for one independent rater.
- **Sample A stays whole,** at 40 items and 10 per stratum, because it carries the reading rule. At 10 per stratum, the Newcombe interval excludes 0 only for differences of about 0.4 to 0.5 (0/10 against 4/10, 1/10 against 6/10). At 5 per stratum, the rule could almost never fire, which would bias D13 towards "no evidence".
- **Sample B is cut to 15 answers.** It keeps the first 10 answers flagged by both judges and the first 5 flagged by one, in the seeded screen order: B01–B13, B19 and B21, with 25 claims. `scripts/d13_scope.py` applies the rule and writes `items_scoped.json` and `scope.json`.
- **What the rule looks at:** only the flag group (`flagged_by`) in the key. Neither a verdict nor an arm enters it. Before fixing the rule, the agent looked at the flag mix of the first 15 screens, 12 by both judges and 3 by one, so that the one-judge group would not be too small. That mix is a design feature, not an outcome.
- **What changes:** Sample B is described per flag group with n = 10 and n = 5, so its intervals are wide. The 15 answers left out are not rated. Only the scoped material is translated, reviewed and released, so the review drops from 261 texts to 200.
- **Order and sessions:** Sample A, then Sample B, in two sessions. The D13 rule for a shortfall still applies: what is rated is analysed, and n is reported.

**Storage.**
- The ratings table is append-only. Row-level security lets a rater read and add only their own rows. No API role can update or delete a rating.
- A changed rating is a new row. The analysis uses the last row per rater and unit made on the reviewed items hash.
- **Saving (changed 2026-10-14, before any rating):**
  - There is no save button. A choice is saved by itself 0.6 s after it settles, so a quick change of mind can leave several rows, and the last one counts.
  - Moving to another screen or signing out first saves what is pending. If that fails, the rater stays on the screen and is told so. Rows made on any other hash (tests) are excluded and counted.
- Each row stores the time spent on its screen.

**Export.** `scripts/d13_export_ratings.py` reads the tables with the project's secret key. It replaces accounts with pseudonyms (R1, R2, … in order of first rating) and writes no e-mail. The export and its hashes are committed before any analysis.

### D14. A judge from a third model family (advisor #16; co-advisor). Paid, about US$ 4.5–6.
- **Judge**:
  - A strong generative model from neither Anthropic nor OpenAI, via OpenRouter, with structured-output support, the provider pinned and fallbacks off.
  - The model ID and effort are fixed in `config/revision.toml` before the first call and recorded in STATE.
  - It uses the frozen judge prompt and schema, including the literal-quote check.
  - A typed-decision model without quotes (Jev or Clef) does not qualify.
- **Gate**:
  - It first judges the 173 test-calibration answers.
  - It proceeds only if every error type with at least 6 items has sensitivity ≥ 0.8 and specificity is ≥ 0.9 in each context.
  - If it fails, the failure is reported in the supplement and the judge goes no further.
- **Then**:
  - It judges one seeded repeat per encounter-arm cell of the frozen final answers (192 answers, seed 20261013).
  - Report the five contrasts as a third automated judge, never pooled with the other two.

**D14 model fixed** (2026-10-13, before any D14 call; owner decision after comparing openrouter.ai/rankings and /benchmarks):
- **Judge:** `google/gemini-3.8-flash`, provider `google-ai-studio` (standard tier), effort medium, 32,000 output tokens, synchronous. It is the top GPQA Diamond model (95.6%) on OpenRouter's benchmark page and the cheapest of the strong third-family candidates (0.75/3.75 USD per million tokens).
- **Fallback:** `qwen/qwen3.8-max-0902` (provider `alibaba`, effort medium). It is tried once, and only if Gemini fails the calibration gate. Both calibration results are reported. No further model is tried.
- **Caveat:** the public benchmarks measure neither judging nor health. The calibration gate is the validation.

## D15. A second executor from another model family (2026-10-14, before any D15 call)

- **Why**: a limitation that remains is "one executor". The revised thesis rests on the D11 decomposition, which so far uses GPT-6 Luna only. This is an exploratory generalization check. It never pools with, or replaces, the frozen results.
- **Executor**: `z-ai/glm-5.3-flash` via OpenRouter.
  - Provider pinned to the developer's own endpoint (`z-ai`, fp8). No fallbacks.
  - Reasoning effort medium. 32,000 output tokens.
  - A similar price tier to Luna. A different family from the generator and from all three judges.
  - Owner choice, 2026-10-14.
- **Arms and inputs**:
  - **Arms:** L00, L10, L01, L11, I10 and I11. Each prompt is byte-identical to the Luna prompt for the same encounter and arm: the frozen renderers, the frozen passage lists, and the frozen empty-evidence block for I10/I11.
  - **Encounters:** the 48 primary encounters.
  - **Repeats:** 1, so 288 generations.
- **Judging**: the primary judge only (Opus 5.5 via OpenRouter, effort low, the frozen prompt and schema), as in D11.
- **Comparison data**: Luna on the same encounters, repeat 1:
  - the frozen L00–L11 records, with their frozen Opus judgments;
  - the D11 I10/I11 records, with their D11 Opus judgments.

  The Luna two-repeat values are also shown for reference.
- **Contrasts**:
  - Statistics: the trajectory bootstrap (10,000 resamples, seed 20261002), per executor.
  - **Per executor:** the five frozen contrasts, plus L00−I10, L10−I10, L01−I11 and L11−I11, on all 48 encounters and on hits and misses.
  - **Between executors:** the executor difference for each contrast (GLM minus Luna, paired by encounter).
- **Reading rule, fixed now** (GLM, all 48 encounters):
  - **"The main pattern held with a second executor"**: L01−L00 > 0 with an interval that excludes 0, AND the L10−L00 interval includes 0.
  - **"The decomposition held"**: L00−I10 > 0 AND L10−I10 on hits > 0, both with intervals that exclude 0.
  - **Otherwise**, each contrast is described plainly as a difference between executors. No mechanism is claimed.
  - **In the paper**, this gets one sentence in the main text whatever the outcome, and the full tables go to the supplement.
- **Cost**: about US$ 6.7. Opus costs US$ 0.0196 per judgment as measured on this route, for 288 judgments; GLM generation costs about US$ 0.3. The command limit is set so that the OpenRouter balance (US$ 9.35) is not exhausted. Failures are counted, with one retry.
- **Amendment** (2026-10-14, before any D15 call):
  - **What has been seen.** While testing the D15 analysis script, Luna's one-repeat values on the same encounters were seen: L00−I10 +0.02 [−0.09, 0.12]; L10−I10 on hits +0.19 [0.00, …]. By themselves they would not meet the "decomposition held" rule, so a one-repeat run has little power for that rule.
  - **What changes.** Nothing in the rule. The interpretation adds two points:
    - If the rule is not met, the paper says "not detectable with one repeat". It does not say "did not hold".
    - The main D15 comparison becomes the executor-difference contrasts (GLM minus Luna repeat 1, paired by encounter). Intervals that include 0 read as "no evidence of a difference between executors at this sample size".

## D11-S. Same-day anchors as comparators (post hoc, after review, 2026-10-14)

- **Status, stated honestly**: post hoc. The independent methods re-review of 2026-10-14 (`docs/reviews/2026-10-14-revision-method-review.md`, §3.3) computed these numbers from uncommitted scratch code **before this entry was written**. This entry and its script only make that computation auditable; nothing here was fixed before the data were seen.
- **Why**: the D11 drift rule did not flag, so the frozen arms became the comparators, as pre-specified. The anchors (L00, L10, L01, L11 regenerated on 2026-10-13 through OpenRouter, the same route and day as I10/I11) are the closer comparator in time and route. Reporting only the frozen comparator, now that the anchor comparison is known, would be selective.
- **Definition**:
  - Executor GPT-6 Luna; primary judge only (Opus 5.5 via OpenRouter, effort low, the frozen prompt and schema); the 48 primary encounters, and the frozen hit/miss split (26/22).
  - I10/I11 against the anchor arms, paired by encounter. Anchors have 1 repeat.
  - Two I-arm versions: the mean of the 2 repeats (as in D11), and repeat 1 only (like for like with the one-repeat anchors).
  - Also reported for reference: the pre-specified comparator (must reproduce the committed D11 `analysis.json`), Luna per repeat (frozen repeat k with I-arm repeat k; repeat 1 must reproduce the D15 Luna comparator), and the GLM (D15) executor difference against each variant.
  - Contrasts: the five frozen contrasts and L00−I10, L10−I10, L01−I11, L11−I11, on all encounters, hits and misses.
  - Trajectory bootstrap, seed 20261002, 10,000 resamples, percentile 95%.
- **Script and output**: `scripts/explore_d11_anchor_comparator.py` → `runs/exploratory/instruction-arms-2026-10-13/anchor_comparator.json`. No paid call.
- **Role**: a sensitivity analysis. The pre-specified D11 comparator (frozen arms, no drift flag) stays primary. No new reading rule is applied.
- **Reading**: the paper reports both comparators side by side. A component is described as robust only if it holds under both comparators and with the second executor (D15, whose six arms were generated in one same-day run); otherwise it is described as dependent on the comparator.
- **Result (recorded after the run, 2026-10-14)**: the script reproduced the committed D11 and D15 Luna values exactly and confirmed the reviewer's numbers. Anchors as comparators, I arms mean of 2 repeats: L00−I10 all +0.05 [0.00, +0.11]; L01−I11 all +0.16 [+0.08, +0.23]; L10−I10 hits +0.27 [+0.10, +0.44]; L10−I10 misses −0.02 [−0.20, +0.17]; L11−I11 misses −0.05 [−0.17, +0.07]; interaction −0.17 [−0.30, −0.02]; L01−L00 +0.27 [+0.16, +0.39]. Like for like (I arms repeat 1): L00−I10 +0.02 [−0.05, +0.09]; L10−I10 hits +0.19 [0.00, +0.38]; misses 0.00 [−0.18, +0.18] without and with history.

## D16. The strict rule on the hit/miss split and on the instruction decomposition (camera-ready, after peer review, 2026-11-23). US$ 0, no call.

- **Status**: EXPLORATORY, post hoc, added after peer review. This entry is written and committed before any D16 number is computed; its commit hash is reported to the orchestrator before the script exists. It is a plan entry, not a pre-registration. Decision: AD-021 in `.specs/STATE.md`; `docs/reviews/2026-11-23-camera-ready-decisions.md`, section 2.3 and decision 27 (section 6). The frozen primary analysis stays the primary result. The strict rule is a sensitivity bound, never a new outcome (as in D5). Automated evaluation on synthetic cases.
- **Why**: the camera-ready states two findings in its abstract that have never been checked with the strict rule of D5, the check that removed the history gain. The claims are identified here by content, not by wording: the abstract candidate of decision 15 and the conclusion of decision 19 are being rewritten (decisions file, section 5).
  - **Claim H** (the hit/miss clause): answers did better when the passages held the needed label text and worse when they did not. In the candidate of decision 15: "answers did better when passages held the needed label text and worse otherwise (post hoc)". The take-home's second sentence carries it too.
  - **Claim I** (the instruction sentence): the instruction to base answers on passages lowered acceptability on its own. In the candidate of decision 15: "Later analyses suggest the instruction to base answers on passages itself lowered acceptability."
- **The result is reported whatever it shows.** No reviewer asked for this check.

### Inputs (all on disk; nothing is generated, judged or retrieved)

- **Encounters**: the 48 primary encounters (`explore_retrieval_hit.primary_encounters`).
- **The split**: exactly as `scripts/explore_retrieval_hit.py` defines it: a hit is an encounter whose frozen top 6 passages hold at least one reference evidence chunk (`evidence_recall` > 0). 26 hits and 22 misses. The split does not depend on the scoring rule.
- **Frozen arms** L00, L10, L01, L11: the frozen records `runs/frozen/final-2026-09-30` and `-retry1` (status fresh, 2 repeats), with the frozen judgments of both judges (`claude-opus-5-5` effort low; `gpt-6.1-sol` effort medium).
- **Instruction arms** I10 and I11 (2 repeats) and the same-day anchor arms L00, L10, L01, L11 (1 repeat): `runs/exploratory/instruction-arms-2026-10-13`, judged by the primary judge only (`anthropic/claude-opus-5.5` via OpenRouter, effort low, the frozen judge prompt), loaded exactly as `scripts/explore_instruction_arms.py` (D11) and `scripts/explore_d11_anchor_comparator.py` (D11-S) load them. I10 is scored as L10 and I11 as L11.
- **The strict rule**: exactly `STRICT_RULES["acceptable"]` of `scripts/explore_strict_threshold.py` (D5): a `partial` verdict on a core label fact or a history application becomes `absent` before the frozen scoring function runs. Every other item, the clarification credit (SCORE-04) and `important_error` are unchanged. The new script imports this code; it does not write the rule again.
- **Cells and intervals**: the encounter-arm value is the mean over scorable repeats. Every interval is `explore_retrieval_hit.cluster_interval`, the function that produced every number listed below in the submitted paper: bootstrap over trajectories, 10,000 resamples, seed 20261002, percentile 95%. (D5 used the STAT-04 code of `glp1rag.analysis2x2` on all 48 encounters; its intervals can differ from `cluster_interval` in the third decimal. D16 computes no interval for an all-48 contrast of the four frozen arms, so the two never compete.)
- **Scorable cells**: each rule is scored by the same code, and n is reported per contrast and rule. If a cell is scorable under one rule and not under the other, the report lists it; each rule keeps its own complete cases, as the frozen code does. No cell is added or dropped by hand.

### The contrasts (the full list; none is added and none is left out)

These are the contrasts of acceptability that the two paragraphs below report in the submitted main text (commit `ab69006`). The paragraphs "Second executor" and "Oracle diagnostic" also report hit/miss and instruction contrasts; they are left out on purpose (see the scope section). Each listed contrast is recomputed with the strict rule: same arms, same comparators, same encounters, same bootstrap. The values shown are the submitted ones (frozen rule), which the script must reproduce.

**Part H. Paragraph "Retrieval hits and misses (post hoc)". Frozen arms, both judges.**

| # | Contrast | Encounters | Submitted, primary judge | Submitted, secondary judge |
|---|---|---|---|---|
| H1 | L10 − L00 | 26 hits | +0.23 [+0.07, +0.40] | +0.33 |
| H2 | L11 − L01 | 26 hits | +0.06 [−0.14, +0.24] | +0.08 |
| H3 | L10 − L00 | 22 misses | −0.30 [−0.44, −0.14] | −0.14 |
| H4 | L11 − L01 | 22 misses | −0.34 [−0.46, −0.23] | −0.23 |

Levels and the component that the same paragraph reports, recomputed as description only (they are not contrasts and enter no rule):
- the per-arm means of L00, L10, L01 and L11 on hits and on misses, both judges (submitted: L00 0.58 on hits and 0.57 on misses; L11 0.87 on hits);
- `facts_ok` and `important_error` per arm on hits and misses, both judges, as in `scripts/explore_core_facts.py` (submitted, primary judge, misses: core-fact satisfaction 0.66 in L00 and 0.34 in L10; important errors 0.00 and 0.00). `important_error` cannot change under the strict rule; the script asserts that.

**Part I. Paragraph "Instruction without passages (post-freeze)". GPT-6 Luna, primary judge only (the only judge that scored these arms).**

| # | Contrast | Encounters | Comparators | Submitted |
|---|---|---|---|---|
| I1 | L00 − I10 | all 48 | frozen arms (pre-specified, D11) | +0.10 [+0.02, +0.19] |
| I2 | L01 − I11 | all 48 | frozen arms | +0.14 [+0.07, +0.20] |
| I3 | L10 − I10 | 26 hits | frozen arms | +0.27 [+0.12, +0.41] |
| I4 | L11 − I11 | 26 hits | frozen arms | +0.19 [+0.02, +0.34] |
| I5 | L10 − I10 | 22 misses | frozen arms | −0.11 [−0.18, −0.05] |
| I6 | L11 − I11 | 22 misses | frozen arms | −0.20 [−0.32, −0.10] |
| I7 | L10 − I10 | all 48 | frozen arms | +0.09 [−0.01, +0.20] |
| I8 | L00 − I10 | all 48 | same-day anchors (post hoc, D11-S), I arms as the mean of 2 repeats | +0.05 [0.00, +0.11] |
| I9 | L10 − I10 | 22 misses | same-day anchors | −0.02 [−0.20, +0.17] |
| I10 | L11 − I11 | 22 misses | same-day anchors | −0.05 [−0.17, +0.07] |
| I11 | L10 − I10 | 26 hits | same-day anchors | +0.27 [+0.10, +0.44] |

The same paragraph states one identity: over all 48 encounters, passages over instruction (I7, +0.09) and instruction over none (−I1, −0.10) sum to the frozen L10 − L00 (−0.01). The script reports the first two terms under the strict rule. The third term, the strict L10 − L00 on all 48, is a point estimate only: it is asserted equal to the D5 record (0.0729…, to 1e-12), and D16 computes no interval for it. Also reported as description: the per-arm means of I10 and I11 on all encounters, hits and misses (submitted in Supplement S17: 0.47 and 0.64; 0.54 and 0.67; 0.39 and 0.59), and the D11 reading labels (`reading_misses`, `reading_hits` of `explore_instruction_arms.py`) applied to the strict contrasts, as information only.

### Gates (before any strict contrast is computed or printed)

1. **Reproduction, frozen rule.** With the verdicts unchanged, the script must reproduce:
   - `runs/exploratory/retrieval-hit-2026-09-30/report.json` (both judges, both subsets: n, per-arm means, H1 to H4 with intervals);
   - `runs/exploratory/core-facts-2026-10-14/report.json` (`facts_ok`, `important_error` by subset);
   - `runs/exploratory/instruction-arms-2026-10-13/analysis.json` (all, hits, misses: per-arm means and the contrasts);
   - `runs/exploratory/instruction-arms-2026-10-13/anchor_comparator.json`, variant `anchor_comparator`: every per-arm mean and every contrast of its three subsets (all, hits, misses).

   Estimates and interval bounds must match to 1e-12. Rounded as defined under "Rounding" below, they must equal every value in the two tables above. If anything differs, the script stops, writes no report and prints no strict number, and the failure is reported to the orchestrator.
2. **Strict rule applied as in D5.** The strict per-arm means of L00, L10, L01 and L11 on all 48 encounters, per judge, must equal `judges.*.strict_rule.acceptable_strict.per_arm` of `runs/exploratory/strict-threshold-2026-10-13/report.json` to 1e-12. If not, the script stops in the same way.

### Reading rule (fixed now)

**Terms**, all on unrounded values:
- **Sign kept**: the strict estimate is not zero and has the sign of the frozen-rule estimate.
- **Clear**: the strict 95% interval excludes zero on the side of the frozen-rule estimate (lower bound > 0 for a positive estimate, upper bound < 0 for a negative one). A bound equal to zero includes zero.
- **Rule contrasts**: among the contrasts that state the claim (H1 to H4 for claim H; I1 and I2 for claim I), those whose frozen-rule interval excludes zero under the primary judge with the pre-specified comparators. Claim H: H1, H3 and H4 (H2 included zero and carries no claim). Claim I: I1 and I2.
- **Rounding**: every printed value is rounded half away from zero to two decimals, on the decimal representation (`Decimal(repr(x)).quantize(Decimal('0.01'), ROUND_HALF_UP)`), with an explicit sign for contrasts and interval bounds; levels are printed without a sign, as in the paper (0.58). A value that rounds to zero is printed 0.00 without a sign. "Sign kept" and "clear" always use the unrounded values.

**Claim H**, four outcomes, exhaustive and exclusive:
- **H-holds**: under the primary judge H1, H3 and H4 keep their signs and are clear, and under the secondary judge the same three keep their signs. (The submitted paragraph claims intervals under the primary judge and "the same directions" under the secondary.)
- **H-primary-only**: under the primary judge H1, H3 and H4 keep their signs and are clear, and under the secondary judge at least one of the three does not keep its sign.
- **H-direction**: under the primary judge H1, H3 and H4 keep their signs, and at least one of the three is not clear.
- **H-fails**: under the primary judge at least one of H1, H3 and H4 does not keep its sign.

**Claim I**, three outcomes, exhaustive and exclusive:
- **I-holds**: I1 and I2 keep their signs and are clear.
- **I-direction**: I1 and I2 keep their signs, and at least one of the two is not clear.
- **I-fails**: at least one of I1 and I2 does not keep its sign.

**The secondary finding** (decision 27, item 2): "with the instruction held fixed, passages helped on hits" rests on I3 and I4. One flag, independent of the outcome for claim I:
- **Hits-sign-lost**: I3 or I4 does not keep its sign. The report records which.
- I5 and I6 need no rule: the submitted text already reports that they do not hold against the same-day arms.

**"Survives"** means the first outcome (H-holds, I-holds). In every other outcome the claim does not survive. What follows was decided by the owner before any D16 number existed (decisions file, 2.3 and decision 27: "Dizer em todo lugar, por extenso"):
- **The caveat, everywhere.** If a claim does not survive, the four words "under the pre-specified scoring" go wherever the main text states that claim: the abstract, the take-home, the Introduction, the Discussion and the conclusion.
- **Place in the sentence**, fixed by a rule that does not depend on the final wording: the four words follow the claim's predicate directly and come before its "(post hoc)" label. In the instruction sentence they follow "lowered acceptability".
- **The secondary finding.** If hits-sign-lost is flagged, every main-text sentence that says that, with the instruction held fixed, passages helped on hits gains the same four words, and the clause for claim I gains a fixed clause (below).
- **A sign that reverses, in words.** In H-fails and in I-fails the abstract says in words that the finding did not hold when only complete statements counted, as it already says "vanished" for the history gain; the four words alone are not enough there. In H-primary-only, H-direction and I-direction the abstract carries the four words.
- **The conditional abstracts are written before the run.** The manuscript writer writes the conditional versions of the abstract, one for each combination of outcomes that changes it, each within 200 words, and commits them before D16 is run, so that nothing is worded or trimmed after the result is seen. Their place: `docs/reviews/2026-11-23-camera-ready-work/M-abstract-variants.md`, or the file that the orchestrator names when it releases the run. The conditional versions are written for every abstract variant that is still open to the owner's choice when they are committed; or the owner chooses the variant before the run. The run on the real judgments does not start before that commit, and the report records the path and the commit hash of the conditional versions and which of the two happened.
- **Fit.** The length of the text depends on the outcome. Before the run the layout is measured with the longest combination (H-primary-only, I-direction with hits-sign-lost, every caveat). A cut that is needed for fit is made elsewhere and never touches a D16 clause, a caveat or a label. The measurement is the manuscript writer's; it was asked of the orchestrator with the hash of this entry.
- "Direction" and "primary-only" count as not surviving on purpose: the paper calls the history gain "vanished" under the secondary judge, where the strict sign changed and the interval includes zero, so an interval that includes zero is not reported here as a finding that held.

**The clause for the main text.** The owner decided "one clause in the main text" (decisions file, 2.3). So each claim gets one clause in the Results, without numbers, used as written; every number is in the table of the new supplement section ("S21" below). The clause depends only on the outcome:

| Outcome | Clause |
|---|---|
| H-holds | "With only complete statements counted, the split held under the primary judge, with the same directions under the secondary judge (post hoc, added after peer review; Supplement S21)." |
| H-primary-only | "With only complete statements counted, the split held under the primary judge, but the secondary judge did not give the same directions (post hoc, added after peer review; Supplement S21)." |
| H-direction | "With only complete statements counted, the split kept its directions under the primary judge, but not every interval that had excluded zero still did (post hoc, added after peer review; Supplement S21)." |
| H-fails | "With only complete statements counted, the split did not hold (post hoc, added after peer review; Supplement S21)." |
| I-holds | "With only complete statements counted, the instruction cost against the frozen arms held (post hoc, added after peer review; Supplement S21)." |
| I-direction | "With only complete statements counted, the instruction cost against the frozen arms kept its sign, but not both intervals excluded zero (post hoc, added after peer review; Supplement S21)." |
| I-fails | "With only complete statements counted, the instruction cost against the frozen arms did not hold (post hoc, added after peer review; Supplement S21)." |

- **With hits-sign-lost**, the clause for claim I, whatever its outcome, gains one of three fixed forms before its parenthesis, and the report records which of I3 and I4 set the flag:
  - I3 only: "; with the instruction fixed, the gain on hits without history did not keep its sign";
  - I4 only: "; with the instruction fixed, the gain on hits with history did not keep its sign";
  - both: "; with the instruction fixed, the gains on hits did not keep their signs".

  For example, with I-holds and I3 only: "With only complete statements counted, the instruction cost against the frozen arms held; with the instruction fixed, the gain on hits without history did not keep its sign (post hoc, added after peer review; Supplement S21)." The methods reviewer first proposed this clause with the two estimates in it; they are left to the table, because the main-text clauses carry no number, and for that reason the words say which contrast.
- The supplement section defines "held" next to the table: signs kept and intervals clear.

**The other contrasts** (H2, I3 to I7, I8 to I11) enter no rule beyond the hits-sign-lost flag for I3 and I4. The supplement describes each only by whether its sign is kept and whether its interval excludes zero under each rule. The D11-S reading still applies: a component is called robust only if it holds under both comparators and with the second executor, and D16 does not recompute the second executor, so D16 calls no component robust.

### What is already known when this entry is written

- **D5** (`runs/exploratory/strict-threshold-2026-10-13/report.json`, Supplement S16), on all 48 encounters: the strict per-arm means (primary 0.31, 0.39, 0.17, 0.23; secondary 0.24, 0.32, 0.18, 0.22 for L00, L10, L01, L11), the five strict contrasts per judge (L10 − L00 +0.07 and +0.08; L11 − L01 +0.06 and +0.04), the partial counts per arm, and the strict `facts_ok` and `history_ok` per arm.
- **What D5 implies for D16, by arithmetic.** The all-48 strict contrast is the weighted mean of the hit and miss contrasts (26 and 22 encounters), so the strict H1 and H3 are tied together (26·H1 + 22·H3 = 48 × 0.0729 under the primary judge), and so are H2 and H4 (48 × 0.0625). The strict levels bound the instruction contrasts from above: I1 cannot exceed 0.31 and I2 cannot exceed 0.17. Because a strict level cannot exceed its frozen level (the strict rule can only turn a satisfied item into an unsatisfied one), the D5 means also bound the strict levels by subset (for example, strict L10 on hits is at least 0.48 under the primary judge). No bound fixes a sign, and none gives an interval.
- **Under the frozen rule**: the component table of Supplement S10 (`runs/exploratory/core-facts-2026-10-14/report.json`) and every submitted value listed above.
- **Strict personalization.** During the triage of 2026-11-23 the strict personalization contrast was computed outside the repository, with its own bootstrap (L01 − L00 +0.49 [+0.37, +0.62] primary; +0.47 [+0.33, +0.61] secondary; `docs/reviews/2026-11-23-camera-ready-inputs/A-data-fact-check.md`, A1 (e)). It is not used in the paper, the supplement or D16.
- **No strict hit/miss number and no strict instruction-arm number has been computed or seen.** The author of this entry (the analysis agent) read, before writing it, only the committed scripts, the committed reports named above and the submitted text. The triage records agree: finding N4 and section 5.4 (b) of `docs/reviews/2026-11-23-camera-ready-triage.md` ("Today it is not computed"). The verdict counts by hit and miss, and the partial counts of the I arms and the anchors, have not been computed either.

### Scope, and what is left out on purpose

- **The oracle arms (D1) and the second executor (D15) are not recomputed.** The owner's decision covers the two findings that the abstract carries; the abstract states no oracle result and no second-executor result for these two claims. The second-executor and oracle paragraphs keep their frozen-rule numbers and labels.
- **Not recomputed either**: the two-way intervals and the t intervals of the split (Supplement S9), the quote-level hit rule, the one-repeat variants of D11-S, the secondary and absolute outcomes, and the label-silent stratum. Figure 2 is not redrawn.
- **No second judge on the instruction arms** (offered to the owner and not chosen), so Part I is a single-judge result under both rules.
- **Limits that the report states.** The split is observational (not randomized). The I arms and the anchors were generated two weeks after the frozen arms through another route. Every D16 contrast compares two arms at the same history level, so the clarification-credit asymmetry that D5 describes (no-history arms meet history items through a yes/no item that cannot be partial) does not act inside these contrasts. Under the strict rule the levels are low (0.17 to 0.39 on all 48 in D5), which leaves little room for some differences. The paper's clearest support for the instruction cost is the second executor, which D16 does not recompute: whatever the outcome for claim I, it is a strict check of GPT-6 Luna under one judge, and the new supplement section says so in one sentence.

### Script, output and where it is reported

- **Order**: this entry was reviewed by the methods reviewer before its commit (errors only; `docs/reviews/2026-11-23-camera-ready-work/T1-d16-plan-review.md`); its corrections and the owner's decision 27 are written in. The entry is committed alone and its hash is reported. The script and its test on synthetic fixtures are written after that commit; the run on the real judgments waits for the commit of the conditional abstracts.
- **Script**: `scripts/explore_strict_hitmiss.py`, with a focused test on synthetic fixtures (`tests/`). It reuses `strict_judgments` and `STRICT_RULES` (D5), `cell_means`, `evidence_recall` and `cluster_interval` (hit/miss), and the D11 and D11-S loaders and contrast code.
- **Output**: `runs/exploratory/strict-hitmiss-<run date>/report.json`, labelled "EXPLORATORY post hoc sensitivity analysis (plan D16), added after peer review; a sensitivity bound, never a new outcome; automated evaluation on synthetic cases", tracked like the other exploratory reports. It holds both rules side by side for every contrast, the gates, the two outcomes, the hits-sign-lost flag, the clause that this entry assigns to each outcome, and the path and commit hash of the conditional abstracts.
- **Paper**: a new supplement section after S20 with one table (Part H: frozen and strict rule, both judges; Part I: frozen and strict rule, primary judge, both comparators; the strict arm means), and one clause per claim in the main text, as fixed above. Label in both places: "post hoc, added after peer review". The manuscript writer pastes the table and the clauses from `docs/reviews/2026-11-23-camera-ready-work/R1-strict-check-result.md`.

### Result (recorded after the run, 2026-11-23)

- **Released** by the orchestrator after the conditional abstracts were committed (`7c18b45`, `docs/reviews/2026-11-23-camera-ready-work/M-abstract-conditional.md`; the owner had chosen the abstract variant V2b, decision 29) and after the layout was measured with the longest combination (8 pages, 5.3 lines spare, as the release message states). No `runs/exploratory/strict-hitmiss-*` existed before the run. Script: `scripts/explore_strict_hitmiss.py` (commit `aafb69c`, made before the run).
- **Gates**: both passed. The frozen rule reproduced the four committed reports to 1e-12 and every printed value; the strict arm means on all 48 encounters equal the D5 record. A second run gave byte-identical output.
- **Outcome**: claim H is **H-direction** and claim I is **I-direction**; hits-sign-lost is not flagged. Neither claim survives, so both take the caveat "under the pre-specified scoring" wherever they are stated, and the abstract is the conditional version C4. No sign changed in any of the 19 contrasts.
  - Claim H, primary judge, strict: H1 +0.27 [+0.12, +0.44]; H3 −0.16 [−0.32, 0.00]; H4 −0.05 [−0.10, 0.00]. The upper bounds of H3 and H4 are exactly zero, which the entry counts as including zero. The secondary judge keeps the three signs (+0.27, −0.14, −0.05).
  - Claim I, strict: I1 +0.08 [+0.01, +0.16]; I2 +0.04 [−0.02, +0.11]. Against the same-day arms, I8 +0.04 [−0.02, +0.11].
  - Hits with the instruction fixed, strict: I3 +0.33 [+0.18, +0.46]; I4 +0.21 [+0.07, +0.37].
- **Output**: `runs/exploratory/strict-hitmiss-2026-11-23/report.json` and `table_s21.tex`. Full result, the two clauses and the table: `docs/reviews/2026-11-23-camera-ready-work/R1-strict-check-result.md`.
