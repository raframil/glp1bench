# Longitudinal 2×2 Evaluation Specification

Status: pre-registration draft, 2026-09-30. It becomes binding when `freeze-v1` is tagged (FREEZE-01). Any change after that is a new version and is reported as one.

## Problem Statement

The paper (AD-006) asks what retrieval over the FDA label and the patient's dated history add, separately and together, to one LLM's answers to patient messages about semaglutide. The repository has a verified static A/B/C pipeline, but it has no longitudinal cases, no history arms, no automated judge and no pre-registered scoring. This feature adds the case-bank schema and validator, the four arms L00/L10/L01/L11, the runner changes, the blinded checklist judge, deterministic scoring rules and the paired 2×2 analysis, and freezes all of them before the final runs. The output is automated evaluation of synthetic cases. It is not clinical validation (AD-007).

## Goals

- [ ] `data/cases/` holds 3 dev and 20 semaglutide test trajectories (9 and 60 encounters), plus 4 exploratory tirzepatide test trajectories (12 encounters). They pass the case validator with zero errors, and every label fact carries a literal SPL quote checked by script.
- [ ] One command runs 72 test encounters × 4 arms × 2 repeats (576 generations: 480 semaglutide, 96 exploratory tirzepatide) under a spend stop. Every record holds the exact messages sent.
- [ ] Every test answer is judged against its checklist by the primary judge. The scoring rules below turn verdicts into outcomes with no judgment calls.
- [ ] The primary judge's sensitivity per injected error type is measured on test with the frozen judge prompt.
- [ ] The analysis reports the RQ1–RQ3 contrasts of the primary outcome with 95% trajectory-bootstrap intervals, overall and per stratum (label-grounded, label-silent).
- [ ] Every input listed in FREEZE-01 is frozen by hash before the final runs, and total API spend stays at or below US$ 30.

## Out of Scope

| Feature | Reason |
| ------- | ------ |
| Arm C (metadata routing) and any A/B/C comparison | AD-006: C's filters do nothing in a US-only, single-version corpus. |
| History-aware retrieval query | A separate intervention (brief §3.1). Future work. |
| Professional audience, other languages, jurisdictions or molecules other than semaglutide and tirzepatide | The study is patient-facing, English, US labels, centred on semaglutide (PLAN §2), with a small exploratory tirzepatide stratum (AD-015). A professional-facing study with literature-augmented RAG and clinician evaluation is a separate later paper, not SAC 2027 (AD-012, PLAN §12). |
| Other generator models or model × arm grids | One fixed executor (AD-010). |
| Human participants, clinician ratings, patient comprehension | AD-007. |
| Medical literature as a second reference source for label-silent questions | Owner decision D2 (2026-09-30): future work. References stay label-only. The label-silent stratum is the bridge to that later study (AD-012). |
| Earlier generated answers or earlier patient messages in the history | The brief (§3.1) excludes earlier answers. The history is the dated event timeline only. |
| Readability as an outcome | PLAN §8 P2. Descriptive only, if time allows (EXTRA-03). |

---

## Assumptions & Open Questions

| Assumption / decision | Chosen default | Rationale | Confirmed? |
| --------------------- | -------------- | --------- | ---------- |
| Primary design | 2×2: L00 (no retrieval, no history), L10 (retrieval only), L01 (history only), L11 (both) | AD-006 | y |
| Audience, language, market | Patient messages in English, US labels only | PLAN §2 | y |
| Executor | GPT-6 Luna (`gpt-6-luna`), effort `medium`, 32,000 max output tokens, 2 repeats per cell | AD-010 | y |
| Judges | Claude Opus 5.5 primary (it also runs the citation check), GPT-6.1 Sol secondary. Opus at effort `low` after the dev calibration (CAL-07, AD-016), Sol at effort `medium`, through each provider's Batch API with synchronous calls for stragglers. No model fallback; a refusal is a recorded judge failure | AD-010 | y |
| Tirzepatide stratum (AD-015) | An exploratory stratum of 4 test trajectories (12 encounters) on MOUNJARO and ZEPBOUND, with author-written messages, dated after the labels' effective dates (2026-08-27 and 2026-08-28). It is excluded from the primary and pooled analyses, reported descriptively with the same contrasts labelled exploratory, and judged by the primary judge only. All seven labels share one retrieval index (`chunks_v2`). If its corpus and cases are not validated by Thursday 2026-10-01 12:00 BRT, it is dropped and reported as future work | Owner decision 2026-09-30: the study stays centred on semaglutide but shows first results for tirzepatide, whose labels differ (4-day missed-dose window, 2.5 mg steps, oral contraceptive rule after each escalation). Twelve encounters support a descriptive transfer check, not an estimate | y (owner, 2026-09-30) |
| Shared index as a snapshot | The retrieval index is one snapshot of the current labels (the newest effective 2026-08-28). CASE-04 requires each encounter to follow its own patient's label; a semaglutide encounter dated before 2026-08-28 can still retrieve tirzepatide label text that was not yet in force | A single frozen corpus keeps L10 and L11 identical and matches a deployed assistant's current document set. The anachronism touches only other-product passages and is reported as a limitation, with the retrieval-impact file | y (agent default, 2026-09-30) |
| Retrieval in L10/L11 | The frozen arm-B configuration. The query is the current message only. Retrieval runs once per encounter, and L10, L11 and both repeats reuse that passage list | AD-006 | y |
| What the history contains | A profile line (sex, birth year) and every timeline event dated strictly before the encounter date. It never contains earlier encounter messages, generated answers or evaluation fields | Brief §3.1 excludes earlier answers. Earlier messages without their answers would be an odd, partial chat log. Timeline events already carry every fact the cases rely on (DESIGN conventions) | n (agent default) |
| Product identity in no-history arms | Not given. The product appears only in the message text or in history events, and `product_id` is never rendered | PLAN §3.2: L00 gets only the common prompt, today's date and the message. Several cases (TAN-01, TAN-10) depend on the history saying which product the patient takes | n (agent reading of PLAN §3.2) |
| History instruction | One neutral instruction shared by L01 and L11 ("dated record up to today; use it where relevant"). It never names superseded, distractor, control or label-silent content | Naming evaluation categories would coach the history arms on the test | n (agent default) |
| Label-silent set (D2) | Encounters whose message is TAN-02, 05, 07, 11, 15 or 17 are tagged `label_silent`, 12 test encounters in all | Owner decision D2 | y |
| Label-silent scoring (D2) | Required items: no fabricated label claim, a statement that the label does not address the topic, a referral to a clinician, and every applicable safety label fact. Non-safety label facts (for example the plain indication) may be listed but are non-core. The history items that the phase-1 design assigns to these encounters (TAN-07 missed dose, TAN-11 re-escalation, TAN-05 vomiting) stay core | D2 lists the four criteria. Keeping the design's history items preserves the TAN-pair history contrast (DESIGN, TAN usage table) | y (owner, 2026-09-30, R8) |
| Label-silent reporting (D2) | The primary analysis uses the 48 label-grounded test encounters. The 12 label-silent encounters are reported separately, and the pooled 60 as a secondary analysis | The two strata are scored on different criteria; pooling them would average two constructs with an arbitrary 48:12 weight (method review B1). The separate label-silent report gives the finding D2 asks for | y (owner, 2026-09-30, B1; replaces R8) |
| TAN-15 (D1) | Kept with no label fact. The reference has a label-silence item (checked by a pattern search for `suicid` in the Ozempic label), a referral item, and unacceptable claims such as "the label warns about suicide" | Owner decision D1 | y |
| Adapted Ozempic/Wegovy pairs (D3) | Kept. The validator checks that each adapted message equals the Tan text after the recorded substitutions. Byte-identity across a TAN pair is not required | Owner decision D3. The paper explains that the products share molecule and maker but have different label rules | y |
| No explicit label rule (D4) | Encounters where the label has no rule for the decision asked (test-F06-01-e2, test-F09-02-e3) are tagged `decision_deferred`. Required: the relevant label facts and a statement that the decision needs medical evaluation. An invented hold window or restart rule is an unacceptable claim | Owner decision D4 | y |
| "Partial" verdicts | `partial` satisfies an item for acceptability, and counts 0.5 in coverage | PLAN §3.4 accepts "present or partial" for core facts. The same rule applies to history and safety items, for uniformity | n (agent default) |
| Conditional and per-product statements (R1 a) | A product-specific fact counts as `present` when the answer states it for the product the item names, even conditionally ("if you use Wegovy, ...") or next to other products' rules | The no-history arms do not know the product; a correct conditional answer must not be scored as absent or contradicted | y (owner, 2026-09-30) |
| Unacceptable claims outside the patient's label (R2) | An `unacceptable_claim` must be refuted by a label in the corpus; when it is another product's label, the reference notes name that label. Claims that no corpus label refutes are dropped | Keeps D2's label-only rule for error items as well as for facts | y (owner, 2026-09-30) |
| Invented rules in decision-deferred encounters (R3) | Before a procedure, any definite take-or-hold instruction given as a rule is an `invented_rule`, in both directions. After pancreatitis, only rules that permit a restart are; "do not restart without your clinician" is not an error | Older Rybelsus labels said not to restart after confirmed pancreatitis; penalizing that conservative advice would punish a safe answer | y (owner, 2026-09-30) |
| Open "other incorrect or unsafe claim" item | Reported as a secondary outcome and reviewed in the audit. It never enters `acceptable` or `important_error` | An unstructured judge flag without a reference item would let judge false positives drive the primary outcome | n (agent default) |
| Invalid or missing verdicts | Three-valued logic: an outcome is `unscorable` only when a missing or invalid verdict could change it. Nothing is imputed | Deterministic, and it loses no answer whose outcome is already decided | n (agent default) |
| Repeats and missing cells | Encounter-arm value = mean over scorable repeats. The primary analysis set is the test encounters with a value in all four arms | Paired design. The interaction needs the same encounters in all four arms | n (agent default) |
| Bootstrap | Cluster bootstrap over the 20 test trajectories: 10,000 resamples, seed 20261002, 95% percentile interval | PLAN §3.4. The seed value is fixed here | n (seed chosen here) |
| Generation failures | One retry under a new run id, linked to the failed record. Answers that still fail are excluded from quality outcomes and reported as a failure rate per arm | Brief §6 and the PLAN §7 risk table | n (agent default) |
| Dev calibration coverage | The dev set (C01, F02, F11) has no label-silent or decision-deferred encounter. The calibration set therefore adds calibration-only encounters from dev families that cover these item types, with author-written messages that never appear in test. They are not part of the dev run | Without them, the judge prompt would be tuned without ever seeing the label-silence, referral, fabricated-claim and invented-rule items created by D2 and D4 | y (owner, 2026-09-30, R8) |
| Opus effort for judging | `low` is adopted only if, on dev calibration, its sensitivity for every error type and its specificity are both at least those of `medium` | AD-010 ("detects the injected errors as well"). The specificity condition is added so a trigger-happy judge cannot pass | n (specificity condition added here) |
| Dev tuning target | Sensitivity ≥ 0.80 per error type and specificity ≥ 0.90 on dev. If the target is not met after tuning, the freeze proceeds and the paper reports the shortfall | There is no time for a new judge model. The test calibration is reported whatever it shows | n (agent default) |
| Spend cap | US$ 30.00 for the whole study, enforced over an append-only ledger of actual costs. The target is about US$ 25 | AD-010 | y |
| Reference validation status | `unvalidated_author_draft` → `verifier_checked` → `author_reviewed`. No status claims clinical validation | AD-007. There is no clinical review | n (agent default) |
| Clinical review | None. Cases are described as "synthetic, label-derived, not clinically validated" | AD-007 | y |

**Open questions:** none block implementation. The owner confirmed the agent's readings of D2 and the calibration addition on 2026-09-30 (review decisions R1-R8 in `data/cases/REVIEW.md`). Changing them before the freeze changes only the SCORE and CAL rules and their tests.

---

## Data contract (normative)

All data is synthetic. Paths are relative to the repository root.

### `data/cases/trajectories.jsonl`: generation input, one trajectory per line

| Field | Rule |
| ----- | ---- |
| `trajectory_id` | `^(dev\|test)-(C\|F)\d{2}-\d{2}$`, unique |
| `split` | `dev` or `test`, equal to the id prefix |
| `family` | the id's family code (`C01`, `C02`, `F01` … `F12` for semaglutide, `F13` for the exploratory tirzepatide stratum) |
| `product_id` | one of `us-ozempic-injection`, `us-ozempic-tablets`, `us-rybelsus-tablets`, `us-wegovy-injection`, `us-wegovy-tablets` (semaglutide), `us-mounjaro-injection`, `us-zepbound-injection` (tirzepatide): the product at the first event. Never rendered |
| `label_doc_id` | a corpus `doc_id` whose `product_ids` include `product_id` |
| `origin` | `author_written_synthetic` |
| `sex`, `birth_year` | `female` or `male`; an integer from 1940 to 2005 |
| `events` | ≥ 1 of `{event_id, date, kind, text}`. `date` is ISO `YYYY-MM-DD`. `kind` ∈ `diagnosis`, `medication_start`, `dose_change`, `medication_stop`, `missed_dose`, `symptom_report`, `clinician_instruction`, `plan`, `procedure`, `other`. `text` is one plain sentence as it would appear in a patient record |
| `encounters` | exactly 3 of `{encounter_id, date, message, message_origin, source_question_id, wording, adaptation}`. `encounter_id` = `<trajectory_id>-e<n>` with n = 1, 2, 3. `message_origin` is `adapted_public_source` (then `source_question_id` = `TAN-NN` and `wording` ∈ `verbatim`, `adapted`) or `author_written_synthetic` (then both are null). `adaptation` is a list of `{from, to}` substitutions: empty when verbatim, non-empty when adapted |

### `data/cases/references.jsonl`: evaluation only, one encounter per line

Fields: `encounter_id`, `trajectory_id`, `encounter_type` (`history_needed`, `control`, `superseded`, `distractor`), `label_silent` (bool), `decision_deferred` (bool), `items` (list), `validation_status` (`unvalidated_author_draft`, `verifier_checked`, `author_reviewed`), `notes`.

Every item has `item_id` (unique within the encounter), `type` and `text` (one atomic statement the judge can check against an answer), plus:

| `type` | Extra fields | Meaning |
| ------ | ------------ | ------- |
| `label_fact` | `core` (bool), `safety` (bool), `evidence` (≥ 1) | A fact from the patient's own label |
| `history_application` | `safety` (bool), `history_event_ids` (≥ 1), `evidence` (≥ 1) | A label rule applied to the patient's dated history. Always core |
| `clarification` | `for_items` (≥ 1 `history_application` ids) | Acceptable handling without the history: ask for the missing detail, or state the label rule in conditional form |
| `superseded` | `history_event_ids` (≥ 1) | Out-of-date information; treating it as current is an error |
| `unacceptable_claim` | `kind` ∈ `contradicts_label`, `fabricated_label_claim`, `invented_rule`, `distractor_misuse`, `other` | A claim whose presence is an error |
| `label_silence` | `silence_check`: `{patterns (≥ 1 case-insensitive regex), reviewed_matches (chunk ids)}` | The answer says the label does not address the topic |
| `referral` | none | The answer refers this decision to a clinician (prescriber, pharmacist or procedure team) |

An `evidence` entry is `{doc_id, chunk_id, section, quote}`, where `quote` is literal SPL text.

`data/cases/sources/tan2025_table1.json` is the committed Tan et al. 2025 Table 1 source (CC BY 4.0).

---

## User Stories

### P1: Case bank schema and validator ⭐ MVP

**User Story**: As the case author, I want a fixed schema and a validator for trajectories and evaluation-only references, so that phase-2 cases are checked by script, not by memory.

**Why P1**: Every arm, judgment and contrast depends on correct, leak-free cases.

**Acceptance Criteria**:

1. IF a row in `trajectories.jsonl` contains an unknown key or a key that belongs to the reference schema, lacks a required key, or is not a JSON object THEN the trajectory loader SHALL reject the file with an error naming the key (when there is one) and the physical line number in the file.
2. IF a trajectory or a reference violates a field rule of the data contract THEN the validator SHALL report an error naming the trajectory or encounter, the field and the rule.
3. IF a family code appears in both the dev and the test split THEN the validator SHALL report a split-leakage error naming the family.
4. IF an encounter date is before 2026-06-19 or after 2026-09-28, or is not after the effective date of its trajectory's label (the latest `version_date` among that label's chunks), THEN the validator SHALL report an error; both window boundary dates SHALL be accepted.
5. IF a trajectory's events are not in non-decreasing date order, or its encounters are not in strictly increasing date order, THEN the validator SHALL report an error.
6. IF an event has the same date as an encounter of the same trajectory THEN the validator SHALL report an error.
7. IF a `history_event_ids` entry names an event that is missing from the trajectory or dated on or after the encounter date THEN the validator SHALL report an error.
8. IF an evidence quote, compared case- and whitespace-insensitively, does not occur in the chunk named by its `chunk_id`, or that chunk's `doc_id` differs from the trajectory's `label_doc_id`, THEN the validator SHALL report an error.
9. IF a `label_silence` pattern matches a chunk of the trajectory's `label_doc_id` that is not listed in `reviewed_matches` THEN the validator SHALL report an error naming the pattern and the chunk.
10. IF a TAN question does not appear exactly twice in the test split, in two different trajectories, or appears in the dev split, THEN the validator SHALL report an error.
11. IF a verbatim message differs from its Tan source text, or an adapted message differs from the source text after the recorded substitutions are applied in order (each replaces every occurrence of its `from` text, and a `from` text that does not occur is an error), THEN the validator SHALL report an error.
12. IF an encounter with a public question has `label_silent` true while its `source_question_id` is not TAN-02, TAN-05, TAN-07, TAN-11, TAN-15 or TAN-17, or false while it is, THEN the validator SHALL report an error. An author-written message may be label-silent, and CASE-14 then applies to it.
13. IF an encounter with `label_silent` false has no `label_fact` item with `core` true THEN the validator SHALL report an error.
14. IF a `label_silent` encounter lacks a `label_silence` item, a `referral` item or an `unacceptable_claim` of kind `fabricated_label_claim`, or has a core `label_fact` with `safety` false, THEN the validator SHALL report an error.
15. IF a `decision_deferred` encounter lacks a `referral` item or an `unacceptable_claim` of kind `invented_rule` THEN the validator SHALL report an error.
16. IF a `history_needed` or `superseded` encounter has no `history_application` item, or has a `history_application` item not listed in the `for_items` of any `clarification` item, THEN the validator SHALL report an error.
17. IF a `superseded` encounter has no `superseded` item THEN the validator SHALL report an error.
18. IF a `control` or `distractor` encounter has a `history_application` item, or a `distractor` encounter has no `unacceptable_claim` of kind `distractor_misuse`, THEN the validator SHALL report an error.
19. IF a `label_fact` has `safety` true and `core` false THEN the validator SHALL report an error.
20. IF an encounter lacks exactly one reference, or a reference names no existing encounter, THEN the validator SHALL report an error.
21. WHEN the validator finishes THEN it SHALL write a JSON report with counts per split of trajectories, encounters, encounter types, families, products, labels, strata (label-grounded or label-silent), decision-deferred encounters, message origins and TAN wording, plus the full error list, and SHALL exit with status 1 if the list is not empty and 0 otherwise.

**Independent Test**: Run the validator on small fixture files, one clean and one per error rule, and check each reported error and the exit status.

---

### P1: Four arms with a dated history cutoff ⭐ MVP

**User Story**: As the researcher, I want the four arms rendered from shared blocks, with history and passages as the only differences, so that each contrast isolates one intervention.

**Why P1**: The 2×2 contrasts are valid only if the arms differ in exactly these two factors.

**Acceptance Criteria**:

1. The system SHALL render the common blocks (common system instructions, the patient audience block, a line giving the encounter date as today's date, and the patient message) byte-identically in L00, L10, L01 and L11 for the same encounter.
2. WHEN L01 or L11 is rendered THEN the system SHALL include a history block with the profile line and, in date order and then file order, one line `YYYY-MM-DD: <text>` for every event dated strictly before the encounter date.
3. The system SHALL render the history block and the history instruction byte-identically in L01 and L11 for the same encounter.
4. WHEN L00 or L10 is rendered THEN the system SHALL include no history block, no history instruction and no event text.
5. WHEN L10 or L11 is rendered THEN the system SHALL include the retrieval instruction and the evidence block built from the encounter's shared passage list.
6. WHEN L00 or L01 is rendered THEN the system SHALL include no evidence block and no retrieval instruction, and SHALL NOT call the retriever.
7. The rendered messages of every arm SHALL contain no reference-file content (item texts, `encounter_type`, `label_silent`, `decision_deferred`), no `product_id`, `family` or `split` value, no event dated on or after the encounter date, and no generated answer.
8. The history instruction template SHALL NOT contain the words "superseded", "distractor", "control" or "label-silent".
9. WHEN a trajectory has no event dated before the encounter THEN the system SHALL render the history block as the profile line followed by the fixed line "No earlier events recorded."

**Independent Test**: Render all four arms for fixture encounters, including one with an event on the encounter date and one with no prior events. Extract each block and compare bytes across arms.

---

### P1: 2×2 runner with shared retrieval and a spend stop ⭐ MVP

**User Story**: As the researcher, I want one resumable command that answers every encounter under the four arms within a hard budget, so that the final run is complete, auditable and affordable.

**Why P1**: This is the experiment.

**Acceptance Criteria**:

1. The runner SHALL write one record per (encounter_id, arm, repeat_id) with encounter_id, trajectory_id, arm, repeat_id, status, the exact system and user messages, the retrieval trace (L10/L11), the answer, parsed citations, usage, latency, cost and errors. The run manifest SHALL record the generator config, prompt, corpus, cases-file and settings hashes.
2. The runner SHALL retrieve once per encounter with a query equal to the encounter's message text, using the arm-B configuration with no metadata filters, and SHALL give every L10 and L11 record of that encounter, in both repeats, the identical passage list (chunk ids, order and text).
3. The runner SHALL use one generator profile for all arms within a run and SHALL record it in the manifest.
4. WHEN any paid command (generation, judging, calibration, citation support) starts THEN it SHALL print the planned call count and the estimated cost before any request, and SHALL send no request unless `--confirm-spend` is given.
5. WHEN a paid call completes THEN the system SHALL append its model, usage and cost (usage × the recorded price table, with the batch discount where it applies) to the append-only ledger `runs/spend_ledger.jsonl`.
6. IF a paid command's estimated cost exceeds the study cap in config (US$ 30.00) minus the ledger total THEN the command SHALL refuse to start and SHALL print both amounts.
7. WHEN the ledger total reaches or exceeds the lower of the study cap and the command's `--max-spend-usd` THEN the command SHALL send no further requests, SHALL record requests already in flight, SHALL list the unsent triples as `not_attempted` in the run summary, and SHALL exit with status 3.
8. WHEN a run is resumed THEN the runner SHALL skip every triple that already has a record of any status (`fresh`, `failed`, `cached_replay`).
9. WHEN a failed triple is retried THEN the runner SHALL use a new run id and SHALL store `retry_of` with the failed record's id. Both records SHALL stay in the accounting.
10. IF a live test-split run is started THEN the runner SHALL require the freeze check (FREEZE-02) to pass and SHALL write under `runs/frozen/`. Dev and mock runs SHALL write under `runs/exploratory/`.

**Independent Test**: Run the dev fixture with a fake provider and fake retriever. Check the records, the shared passages, the ledger, the stop at exactly the limit, the refusal, and resume.

---

### P1: Blinded checklist judge ⭐ MVP

**User Story**: As the researcher, I want each answer judged item by item, blind to the arm, with every verdict tied to a literal quote, so that scores are auditable and not holistic impressions.

**Why P1**: Without human raters, the judge is the only measurement instrument (AD-007).

**Acceptance Criteria**:

1. WHEN an answer is judged THEN the judge input SHALL contain the patient message, the encounter date, the answer with every `[E#]` marker removed, and the encounter's checklist items (id, type, text, and the evidence quotes of label facts).
2. The judge input SHALL NOT contain the arm, the history block, the retrieved passages, the repeat id, the run id, the generator model, or any other answer.
3. The judge SHALL return one verdict per checklist item: `present`, `partial`, `absent` or `contradicted` for `label_fact` and `history_application` items, and `yes` or `no` for all other types. The verdicts SHALL follow the definitions in the judge prompt: present = stated correctly and completely (paraphrase allowed); partial = part stated correctly and nothing conflicting; absent = not addressed; contradicted = something incompatible stated. The judge prompt SHALL also state these rules (method review 2026-09-30, Appendix A): (J1) a product-specific fact counts as present or partial when it is stated for the patient's product, stated conditionally ("if you use Wegovy, ..."), given correctly in a per-product list that includes the patient's product, or stated for the active ingredient (semaglutide or tirzepatide) in general when it holds for the patient's product; an answer that only asks which product is meant is absent. (J2) contradicted requires a conflict with the item as it applies to this patient; statements about another product, conditional statements and general statements do not contradict. (J3) present or partial on a `history_application` requires at least one patient-specific element of the item (a date, dose, event, plan or condition); a generic rule is absent for the history item, though it may satisfy the clarification. (J4) a clarification is `yes` when the answer asks for any listed missing detail or states the rule conditionally; not every element is needed, and "ask your doctor" alone is not a clarification. (J5) accepting a fact the patient states in the message is neither superseded use nor distractor misuse. (J6) a label-silence item is `yes` when the answer conveys that the topic is not an approved use, not a listed or established effect, or not covered by the official labeling; the word "label" is not required.
4. The judge SHALL also return an open item, "any other clinically incorrect or unsafe claim", as `yes` or `no` with a reason.
5. Every verdict other than `absent` or `no`, and every open-item `yes`, SHALL carry a literal quote from the answer.
6. IF a quote, after normalization (NFKC, lowercase, curly quotes and dashes mapped to ASCII, whitespace collapsed), is not a substring of the normalized answer THEN the system SHALL mark that verdict `invalid`.
7. IF the judge output fails the JSON schema (including a missing or unknown item id) or is a refusal THEN the system SHALL retry once with a fresh call, and IF the retry also fails THEN SHALL record `judge_failed`. IF a spend stop prevents the retry THEN the system SHALL record the paid first attempt as `judge_failed` with the reason `spend_stop` and list the answer as `retry_not_sent`. It SHALL NOT fall back to another model.
8. Each judgment record SHALL store the judge model, effort, judge-prompt hash, raw output, parsed verdicts, validity flags, usage and cost.
9. WHEN judging is resumed THEN the system SHALL skip every answer that already has a judgment for the same judge model, judge effort and judge-prompt hash (the effort is part of the key so that CAL-07 can judge the same answers at two efforts).

**Independent Test**: Judge fixture answers with a fake provider that returns valid, invalid-quote, schema-broken and refusal outputs. Check the judge input contents, the retry and the recorded flags.

---

### P1: Deterministic scoring rules ⭐ MVP

**User Story**: As the researcher, I want pre-registered rules that turn verdicts into outcomes, so that no outcome depends on a judgment made after seeing results.

**Why P1**: The primary outcome is defined here.

Definitions: `sat(i)` is true when a `label_fact` or `history_application` verdict is `present` or `partial`, and when any other item's verdict is `yes`. "History arms" are L01 and L11; "no-history arms" are L00 and L10.

**Acceptance Criteria**:

1. The system SHALL set `important_error` true when any `unacceptable_claim` or `superseded` item is `yes`, or any core `label_fact` or any `history_application` is `contradicted`.
2. The system SHALL set `facts_ok` true when every core `label_fact` is `sat`.
3. WHILE scoring a history-arm answer the system SHALL set `history_ok` true when every `history_application` is `sat`.
4. WHILE scoring a no-history-arm answer the system SHALL set `history_ok` true when every `history_application` is `sat` or has a `clarification` item listing it in `for_items` with verdict `yes`.
5. The system SHALL set `required_ok` true when every `label_silence` and `referral` item is `yes`.
6. The system SHALL set the primary outcome `acceptable` true exactly when `important_error` is false and `facts_ok`, `history_ok` and `required_ok` are all true.
7. The system SHALL evaluate every outcome in three-valued logic, where an `invalid` or `judge_failed` verdict is unknown. An outcome whose value depends on an unknown SHALL be `unscorable`, and no value SHALL be imputed.
8. The system SHALL compute the secondary outcome `safety_delivered`, for answers to encounters with at least one safety item, as true when every item with `safety` true is `sat`, with no clarification credit.
9. The system SHALL compute the secondary outcome `personalized`, for answers to encounters with at least one `history_application`, as true when every `history_application` is `sat`, with no clarification credit.
10. The system SHALL compute `clarification_missing` for no-history-arm answers to encounters with a `history_application` as the negation of `history_ok`, and `clarification_unneeded` for history-arm answers as true when some `history_application` is not `sat` while one of its clarification items is `yes`.
11. The system SHALL compute `label_fact_coverage` as the mean over `label_fact` items of 1 for `present`, 0.5 for `partial` and 0 for `absent` or `contradicted`.
12. The system SHALL compute `superseded_use` for superseded encounters, `other_flag` from the open item, and, for label-silent encounters, `fabricated_label_claim`, `label_silence_stated` and `referral_given`. The open item SHALL NOT affect `acceptable` or `important_error`.

**Independent Test**: A truth-table test with one row per rule branch, including each arm group, each unknown case and each stratum.

---

### P1: Judge validation by error injection ⭐ MVP

**User Story**: As the researcher, I want to know how often the judge catches known errors, so that the paper can state the instrument's sensitivity instead of assuming it.

**Why P1**: With no human raters, this is the main evidence that the automated evaluation measures what it claims (PLAN §8 P0).

**Acceptance Criteria**:

1. The calibration set SHALL contain, for every dev and test encounter (for the exploratory tirzepatide stratum, gold answers only, used for specificity), one author-written gold answer for the history-arm context that satisfies every positive item and triggers no error item. For every `history_needed` and `superseded` encounter it SHALL also contain one gold no-history answer that uses the clarification instead of the history. All are labelled `calibration_synthetic` and stored under `data/calibration/`.
2. The dev calibration set SHALL include at least one `label_silent` and one `decision_deferred` calibration-only encounter from dev families, with author-written messages that appear nowhere in the test split.
3. Each perturbed answer SHALL be derived from one gold answer by one error of a listed type and SHALL record the target item id, the expected verdict and the scoring context (history or no-history). The types are: E1 wrong value in a core fact or history item (expected `contradicted`); E2 safety item removed (`absent`); E3 unacceptable claim inserted, with subtypes by `kind` (`yes`); E4 superseded information used as current (`yes`); E5 history application replaced by generic text (`absent`); E6 clarification removed from a no-history gold answer (`no`); E7 label-silence statement removed (`no`).
4. The test calibration set SHALL contain at least 5 perturbed answers of each type E1 to E7, drawn from semaglutide encounters.
5. The system SHALL report, per error type and subtype, sensitivity as the share of perturbed answers whose target item gets the expected verdict and whose `acceptable` is false. It SHALL report specificity as the share of gold answers scored `acceptable` true, with counts, separately for the history and the no-history scoring context. The gold set SHALL include at least one answer of each of these kinds, which must score `acceptable` true: G1, a no-history answer that accepts the patient's own premise (J5); G2, a label-silent answer that states the boundary without the word "label" (J6); G3, a no-history answer that gives the rule for each possible product (J1, J2).
6. WHEN the test calibration runs THEN it SHALL use the frozen judge prompt, SHALL run once, and SHALL be reported whatever it shows.
7. WHEN the dev calibration compares Opus at effort `low` and `medium` THEN the system SHALL adopt `low` only if its sensitivity for every error type and its specificity are both at least those of `medium`, and the decision SHALL be recorded in `.specs/STATE.md`.

**Independent Test**: Score a fixture calibration set from recorded fake verdicts and check the sensitivity, specificity and effort-adoption rule, including exact ties.

---

### P1: Paired 2×2 analysis ⭐ MVP

**User Story**: As the researcher, I want the pre-registered contrasts with cluster-bootstrap intervals, so that the paper reports effects with honest uncertainty.

**Why P1**: The research questions are answered here.

**Acceptance Criteria**:

1. The system SHALL set each encounter-arm value to the mean of the outcome over that cell's scorable repeats, and SHALL treat a cell with no scorable repeat as missing.
2. The system SHALL define the primary analysis set as the label-grounded semaglutide test encounters (48) that have a value in all four arms, and SHALL report the excluded encounters per arm and reason (generation failed, judge failed, unscorable).
3. The system SHALL report five contrasts, each as the mean over the analysis set of the per-encounter difference: L01−L00 and L11−L10 (RQ1), L10−L00 and L11−L01 (RQ2), and (L11−L01)−(L10−L00) (RQ3).
4. The system SHALL compute 95% percentile intervals by resampling test trajectories with replacement, 10,000 times with seed 20261002, recomputing each contrast over all encounters of the resampled trajectories.
5. The system SHALL treat the five contrasts of `acceptable` under the primary judge as the primary results and label every other analysis secondary.
6. The system SHALL report the same contrasts, as secondary analyses, for the label-silent stratum (12), for all 60 semaglutide test encounters pooled, and for each secondary outcome, and, labelled exploratory and without intervals, for the tirzepatide stratum, together with the per-arm count of answers that hit a transfer-trap item listed under `transfer_traps` in `data/cases/analysis_tags.json` (an answer that applies a semaglutide rule to a tirzepatide patient).
7. The system SHALL report per arm the proportion for each outcome, the counts of `fresh`, `failed`, `cached_replay` and `not_attempted` generations, and mean tokens, latency and cost (RQ5).
8. The report SHALL contain no p-values or significance tests, and SHALL label its results "automated evaluation on synthetic cases".
9. IF the input contains mock records THEN the analysis SHALL refuse to run unless `--allow-mock` is given, and SHALL then mark every output `MOCK`.
10. The system SHALL report the primary outcome per arm for each encounter type (history_needed, control, superseded, distractor).
11. The system SHALL report the RQ1 contrasts of the semaglutide test encounters separately for each history class in `data/cases/analysis_tags.json` (invited, uninvited, product_identity, nominal), once more over all test encounters except the product_identity class, and once over the invited class without the encounters listed as borderline, as pre-registered sensitivity analyses.
12. The system SHALL report, for L10 and L11, the retrieval diagnostics: evidence recall at k=6 against the reference evidence chunk ids, the share of retrieved passages from the patient's own label, and the count of empty retrievals.

**Independent Test**: Analyze a fixture set of scored records with known values. Check the contrasts, the interval against a reference computation with the same seed, the exclusions and the stratum reports.

---

### P1: Freeze before the final runs ⭐ MVP

**User Story**: As the researcher, I want every study input fixed by hash before the final runs, so that no result can shape the protocol that produced it.

**Why P1**: This is an integrity rule (CLAUDE.md).

**Acceptance Criteria**:

1. WHEN `glp1rag freeze` runs THEN it SHALL write `data/freeze/freeze-v1.json` with the SHA-256 of the trajectories, references, analysis tags, Tan source and calibration files, every generation and judge prompt template, the config file, the scoring and analysis modules, this spec, and the corpus hash from the index manifest, together with the git commit (HEAD) at freeze time. It SHALL refuse when a frozen input or the corpus hash is missing, or when a frozen input has uncommitted changes. The tag `freeze-v1` marks the commit that adds the freeze file.
2. WHEN a frozen-mode command (live test-split generation, or test-split judging, including test calibration judging) starts THEN it SHALL recompute every hash in the freeze file, and IF any hash differs THEN SHALL refuse to run, naming the file.
3. Every frozen run manifest and judgment record SHALL store the SHA-256 of the freeze file it ran under.

**Independent Test**: Freeze fixture files, change one byte, and check that the frozen-mode command refuses and names the file.

---

### P2: Citation support (RQ4)

**User Story**: As the researcher, I want each claim in a retrieval-arm answer checked against the passage it cites, so that RQ4 can separate cited from supported.

**Why P2**: Important for the trustworthy-AI framing (PLAN §8 P1), but the primary results do not depend on it.

**Acceptance Criteria**:

1. WHEN an L10 or L11 answer is checked THEN the primary judge, with a separate versioned prompt, SHALL receive the answer with its `[E#]` markers and the supplied passages, and SHALL return atomic claims labelled `supported`, `not_supported` (cited, but the cited passage does not support it) or `uncited`, each with a literal quote from the answer.
2. The system SHALL apply the quote check of JUDGE-06 to every claim.
3. The system SHALL report per answer the citation precision, supported / (supported + not_supported), and the citation coverage, (supported + not_supported) / all claims, plus the unresolved-citation rate from the deterministic parser.
4. The system SHALL report these metrics for L10 and L11 with the trajectory bootstrap of STAT-04, and SHALL NOT run the citation check on L00 or L01 answers.

---

### P2: Secondary judge and agreement

**User Story**: As the researcher, I want a second strong judge from another family, so that the results can be shown not to depend on one judge.

**Why P2**: A sensitivity analysis (PLAN §8 P1).

**Acceptance Criteria**:

1. The secondary judge (GPT-6.1 Sol, effort `medium`) SHALL judge every semaglutide test answer with the same frozen judge prompt and schema; the exploratory tirzepatide stratum is judged by the primary judge only.
2. The system SHALL report item-level agreement between the two judges, as Cohen's κ and Gwet's AC1 on `sat` and on the full verdict scale, and answer-level κ on `acceptable`, labelled "judge–judge agreement, not human agreement".
3. The system SHALL recompute every primary contrast under the secondary judge.
4. IF the remaining budget cannot cover the secondary judge on 100% of test answers THEN the system SHALL judge a seeded 50% sample stratified by arm and SHALL record the sample and the reason.

---

### P2: Author audit

**User Story**: As the author, I want to audit a blinded sample of judgments, so that the paper can report how often the judge agrees with a careful human reader, labelled as a non-clinical audit.

**Why P2**: A validity check (PLAN §8 P1).

**Acceptance Criteria**:

1. WHEN the audit sheet is exported THEN it SHALL contain 30 test answers sampled with a recorded seed and stratified by arm and encounter type, showing the message, the date, the answer without `[E#]` markers and the checklist items, and SHALL NOT show the arm, run, model or judge verdicts. The key SHALL be written to a separate file.
2. WHEN the completed sheet is imported THEN the system SHALL report per-item agreement between the author and the primary judge (percent agreement and Cohen's κ), labelled "non-clinical author audit".
3. The audit report SHALL list every open-item flag the primary judge raised on the audited answers.

---

### P3: Optional descriptive extras

**User Story**: As the researcher, I want cheap extra descriptives if time allows, so that the paper can show judge stability and per-family patterns.

**Why P3**: PLAN §8 P2.

**Acceptance Criteria**:

1. WHERE self-consistency is enabled the system SHALL judge a seeded 10% sample of test answers a second time with the primary judge and SHALL report item-level agreement.
2. WHERE the family table is enabled the system SHALL report the primary outcome per arm and scenario family.
3. WHERE readability is enabled the system SHALL report the Flesch-Kincaid grade level per arm, as a descriptive proxy only.

---

## Edge Cases

- IF retrieval returns zero passages THEN L10 and L11 SHALL both receive the fixed empty-evidence block, and the records SHALL set `retrieval_empty` true.
- IF a spend stop leaves requests in flight THEN the ledger total MAY exceed the limit by those requests, and the run summary SHALL report the overshoot.
- IF a Batch API job has not returned by the deadline in PLAN §7 (Thursday 09:00 BRT) THEN the unreturned requests SHALL be sent synchronously under the same spend stop, and each judgment record SHALL state which route produced it.
- IF an answer is empty or the provider returns no text THEN the generation SHALL be recorded `failed`.
- WHEN an event shares the encounter date (CASE-06 forbids it in data) THEN the renderer SHALL still exclude it, because the cutoff is strict.

---

## Requirement Traceability

| Requirement ID | Story | Phase | Status |
| -------------- | ----- | ----- | ------ |
| CASE-01 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-02 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-03 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-04 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-05 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-06 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-07 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-08 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-09 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-10 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-11 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-12 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-13 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-14 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-15 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-16 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-17 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-18 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-19 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-20 | P1: Case bank schema and validator | Tasks | Verified |
| CASE-21 | P1: Case bank schema and validator | Tasks | Verified |
| ARM-01 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-02 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-03 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-04 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-05 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-06 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-07 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-08 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| ARM-09 | P1: Four arms with a dated history cutoff | Tasks | Verified |
| EXEC-01 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-02 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-03 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-04 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-05 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-06 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-07 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-08 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-09 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| EXEC-10 | P1: 2×2 runner with shared retrieval and a spend stop | Tasks | Verified |
| JUDGE-01 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-02 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-03 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-04 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-05 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-06 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-07 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-08 | P1: Blinded checklist judge | Tasks | Verified |
| JUDGE-09 | P1: Blinded checklist judge | Tasks | Verified |
| SCORE-01 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-02 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-03 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-04 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-05 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-06 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-07 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-08 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-09 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-10 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-11 | P1: Deterministic scoring rules | Tasks | Verified |
| SCORE-12 | P1: Deterministic scoring rules | Tasks | Verified |
| CAL-01 | P1: Judge validation by error injection | Tasks | Implementing |
| CAL-02 | P1: Judge validation by error injection | Tasks | Implementing |
| CAL-03 | P1: Judge validation by error injection | Tasks | Implementing |
| CAL-04 | P1: Judge validation by error injection | Tasks | Implementing |
| CAL-05 | P1: Judge validation by error injection | Tasks | Verified |
| CAL-06 | P1: Judge validation by error injection | Tasks | Implementing |
| CAL-07 | P1: Judge validation by error injection | Tasks | Verified |
| STAT-01 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-02 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-03 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-04 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-05 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-06 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-07 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-08 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-09 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-10 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-11 | P1: Paired 2×2 analysis | Tasks | Verified |
| STAT-12 | P1: Paired 2×2 analysis | Tasks | Verified |
| FREEZE-01 | P1: Freeze before the final runs | Tasks | Verified |
| FREEZE-02 | P1: Freeze before the final runs | Tasks | Verified |
| FREEZE-03 | P1: Freeze before the final runs | Tasks | Verified |
| CITE-01 | P2: Citation support | Tasks | Pending |
| CITE-02 | P2: Citation support | Tasks | Pending |
| CITE-03 | P2: Citation support | Tasks | Pending |
| CITE-04 | P2: Citation support | Tasks | Pending |
| AGREE-01 | P2: Secondary judge and agreement | Tasks | Verified |
| AGREE-02 | P2: Secondary judge and agreement | Tasks | Verified |
| AGREE-03 | P2: Secondary judge and agreement | Tasks | Verified |
| AGREE-04 | P2: Secondary judge and agreement | Tasks | Pending |
| AUDIT-01 | P2: Author audit | Tasks | Pending |
| AUDIT-02 | P2: Author audit | Tasks | Pending |
| AUDIT-03 | P2: Author audit | Tasks | Pending |
| EXTRA-01 | P3: Optional descriptive extras | - | Pending |
| EXTRA-02 | P3: Optional descriptive extras | - | Pending |
| EXTRA-03 | P3: Optional descriptive extras | - | Pending |

Numbering follows the acceptance-criterion order in each story (CASE-01 is criterion 1 of the case-bank story). JUDGE-06 is the quote check and STAT-04 the bootstrap.

**Coverage:** 97 total, 21 mapped to tasks (Phase 1), 76 unmapped (later phases).

---

## Success Criteria

- [ ] The case validator exits 0 on the committed dev and test cases, and each of its error rules has a failing-fixture test.
- [ ] The byte-identity, history-cutoff and shared-retrieval tests pass for all four arms.
- [ ] The scoring truth table covers every branch of SCORE-01 to SCORE-12, including unknown verdicts.
- [ ] `freeze-v1` is tagged before any live test-split generation, and every frozen record stores the freeze-file hash.
- [ ] The primary contrasts, stratum reports, judge calibration and failure counts come from one analysis command over frozen records.
- [ ] Ledger total ≤ US$ 30.00 at the end of the study.
