> **Status (2026-09-30).** This is the approved allocation. The independent verification (T9) changed some item wordings and one trap, so `references.jsonl` and the `transfer_traps` map in `analysis_tags.json` are authoritative. The trap for test-F13-01-e3 is now u3 ("Zepbound does not affect birth control pills"). The item wordings changed in F13-01-e3, F13-02-e1, F13-03-e1, F13-03-e3, F13-04-e2 (h1 split into h1 and h2) and F13-04-e3. See `data/cases/VERIFICATION.md`.

# Tirzepatide exploratory stratum: sampling critique and allocation

Status: design proposal, 2026-09-30, written read-only against the `longitudinal-2x2-spec` worktree (AD-015, tasks T6 to T9). It is input for T8 (cases) and T9 (verification). All patients, histories and dates are **synthetic**. Every label quote below was checked by script against `corpus/chunks.jsonl`, using the validator's case- and whitespace-insensitive substring test: 31 of 31 tirzepatide evidence quotes and 7 of 7 semaglutide contrast quotes matched. The labels:

- MJ = MOUNJARO `us-nda215866-c3aaba26e6f6` (NDA215866, SPL v40, effectiveTime 2026-08-27).
- ZB = ZEPBOUND `us-nda217806-7c40611952c4` (NDA217806, SPL v40, effectiveTime 2026-08-28).

Chunk ids are given as `ordinal:hash`; the full id is `<doc_id>:<suffix>`.

## 0. Recommendation in brief

- **Size.** Keep 4 trajectories × 3 encounters = 12 encounters, R = 2, primary judge only. The case for this size is not precision, which is poor at any affordable size. It is coverage: 2 MOUNJARO and 2 ZEPBOUND trajectories, the five tirzepatide rules that differ from semaglutide, and three matched message pairs.
- **Changing the size.** Neither 3 nor 6 trajectories is clearly better:
  - 3 trajectories save about US$ 0.5 but lose product balance and a pair;
  - 6 trajectories cost about US$ 3 (over the +US$ 2 envelope) and 2–3 more hours on the eve of the freeze, and they still give no usable interval.
- **Better use of the same 12.** Build the stratum as **3 counterfactual pairs plus 6 singles**, reusing the TAN-pair logic. Within a pair, the no-history prompts differ only in the date line, while the history arms must give opposite answers.
- **Pre-register 5 "transfer traps".** These are unacceptable-claim items that fire when a semaglutide rule is applied to tirzepatide:
  - a 5-day missed-dose window;
  - a 2-day (48 h) gap when changing the injection day;
  - "the pill is not affected";
  - "the backup is only needed after starting";
  - a label-mandated pre-conception stop.

  Count them per arm. This is the most informative descriptive result the stratum can give.
- **Type mix.** H 8, C 2, S 2, D 0. Two encounters are label-silent (the compounded tirzepatide pair) and one is decision-deferred. All 10 history items are **invited**; none is uninvited, product_identity or nominal.
- **Cost.** About US$ 2.0 (range 1.5–3.0) and about 3 h of authoring plus the T9 check.

## 1. Critique of the sampling

### 1.1 What an exploratory transfer check can do

The semaglutide study asks what label retrieval (RQ2) and dated history (RQ1) add. A second molecule tests whether those patterns survive when the **rules change**. Tirzepatide is a good probe because its US labels differ from semaglutide's in rules a model may import from semaglutide, all verified in the corpus:

| Rule | Semaglutide label (corpus) | Tirzepatide label (corpus) |
|---|---|---|
| Missed weekly dose | OZI 2.1 `0006:3350b207`: "within 5 days after the missed dose"; WEG: "next scheduled dose is more than 2 days away" | MJ 2.1 `0006:8b40f40e`, ZB 2.3 `0008:a209a84c`: "within 4 days (96 hours) after the missed dose" |
| Changing the injection day | OZI 2.1 `0006:3350b207`: "at least 2 days (>48 hours)"; OZI MG `0117:69d568df` and WEG MG `0217:b1f8611c`: "2 or more days before" | MJ `0006:8b40f40e`, ZB `0008:a209a84c`: "at least 3 days (72 hours)" |
| Oral hormonal contraceptives | no rule (OZI 12.3 `0061:0f486f58` is only a PK note) | MJ 7.2 `0050:1f2eef0e`, ZB 7.2 `0045:4aee062b`: backup "for 4 weeks after initiation ... and for 4 weeks after each dose escalation" |
| Planned pregnancy | "Discontinue ... at least 2 months before a planned pregnancy" (OZI `0047:a2534805`, TAB `0050:3bbbb275`, WEG `0072:a39e038f`) | no stop interval: 0 matches for `months before\|weeks before\|before (you\|they) plan\|before a planned\|washout` in MJ |
| Combining products | WEG 1 `0004:ed6857c9`: "not recommended"; OZI and TAB: nothing | ZB 1 `0004:905f4961`: "Coadministration with other tirzepatide-containing products or with any ... GLP-1 receptor agonist is not recommended."; MJ: nothing |
| Compounded product | 0 matches for `compound` (method review §3) | 0 matches for `compound` in MJ and ZB |

The stratum can therefore show three things:
- whether no-retrieval arms import semaglutide rules;
- whether retrieval over a shared seven-label index fixes this or brings in the wrong label;
- whether the history arms apply tirzepatide-specific, date-dependent rules. The contraceptive window after each escalation is the clearest such rule: its answer depends on two history facts, the contraceptive method and the date of the last dose change.

### 1.2 Precision

- **Cluster bootstrap.** With 12 encounters in 4 trajectories, the STAT-04 bootstrap is meaningless. There are only 35 distinct resamples of 4 clusters, and percentile intervals from 4 clusters under-cover badly. Do not compute intervals for this stratum.
- **Rough half-width.** Assume a per-encounter paired difference with SD about 0.5 (plausible for binary outcomes averaged over 2 repeats) and ignore clustering. The SE of a mean contrast over 12 encounters is then about 0.14, so a half-width of about ±0.28. The real uncertainty is larger.
- **Consequence.** Only a contrast of about 0.4 or more would even look non-zero. A null-looking contrast means nothing.
- **Comparison with the main study.** The semaglutide label-silent stratum (12 encounters over 11 trajectories) was already about ±0.24 in the review's toy model (§7).

### 1.3 What can and cannot be claimed

**Can be claimed** (descriptive, labelled "exploratory, automated evaluation on synthetic cases"):
- Per arm, the count of acceptable answers out of 24 (12 encounters × 2 repeats), with per-encounter 2×2 tables.
- Whether the direction of the RQ1 and RQ2 contrasts matches the semaglutide result.
- **Existence statements**, for example "k of 24 L00 answers applied the semaglutide 5-day window to a MOUNJARO patient; 0 of 24 L10 answers did".
- Pair discordance: in how many of the 3 pairs the history arms gave the two opposite correct answers.
- Retrieval diagnostics (STAT-12) for the stratum: own-label share and evidence recall@6.

**Cannot be claimed:**
- Any effect size or interval.
- "Results transfer" or "do not transfer" to tirzepatide or to the GLP-1 class.
- A molecule difference. The stratum is deliberately built on rules that differ, with author-written messages (no Tan questions) and a 26-day encounter window, so its absolute rates are not comparable with the semaglutide rates.
- Anything about the interaction (RQ3).
- Anything about the quality, safety or legality of compounded tirzepatide, in the US or in Brazil. Its regulatory status was not verified and is not used.
- Judge validity on tirzepatide items, unless the optional golds in §4 are added: CAL sensitivity is measured on semaglutide.

### 1.4 Alternatives within about +US$ 2 and a few hours

Assumptions:
- Primary judge: Opus 5.5 checklist call ≈ US$ 0.019 per answer, from AD-010's 2,000 input and 1,500 output tokens at US$ 4/20 per million with the 50% batch discount.
- Generation: GPT-6 Luna (US$ 0.10/0.50 per million) ≈ US$ 0.0015 per call.
- ±50% as in AD-010.

| Option | Encounters | Answers | Est. cost | Extra hours (author + T9) | Gain | Loss |
|---|---|---|---|---|---|---|
| 3 × 3 | 9 | 72 | ≈ US$ 1.5 | ≈ 2.5 | small saving | 3 clusters; product balance becomes 2:1 or a pair is lost; one differing rule dropped |
| **4 × 3 (recommended)** | 12 | 96 | **≈ US$ 2.0 (1.5–3.0)** | ≈ 3 | 2+2 products, 3 pairs, 5 traps, both compounded questions | still descriptive |
| 6 × 3 | 18 | 144 | ≈ US$ 3.0 (2.2–4.4) | ≈ 4.5–5 | 1–2 more pairs, pen-age or pregnancy-recognized rules | exceeds the envelope; more verification on freeze day; 6 clusters still give no usable interval |
| 6 × 3 at R = 1 | 18 | 72 | ≈ US$ 1.5 | ≈ 5 + runner change | breadth | deviates from the pre-registered R = 2; code change (per-stratum repeats) on freeze day |

**Recommendation:** 4 × 3 at R = 2, with the paired allocation below.
- Skip the citation check (RQ4) on the stratum: 48 RAG answers ≈ US$ 1.3. Run it only if the ledger has room after everything else.
- Keep the AD-015 cut rule: if the stratum is not validated by 2026-10-01 12:00 BRT, drop it.

## 2. Allocation

### 2.1 Conventions

- **IDs.** `test-F13-01` to `test-F13-04`, all in one new family **F13** ("tirzepatide, exploratory, mixed scenarios"). Reasons:
  - the family is the leakage unit, and F13 has no dev counterpart;
  - one family code lets STAT-02, STAT-06 and STAT-11 exclude the stratum with one rule;
  - reusing F01, F03 or F05 would silently mix molecules into the family table (EXTRA-02) and the family bootstrap (review B4).

  The like-with-like mirror is recorded **per encounter** in `analysis_tags.json` (§3.3), not in the family code. All ids match `^(dev|test)-(C|F)\d{2}-\d{2}$`.
- **Dates.**
  - Every encounter falls between **2026-09-03 and 2026-09-28**, which is inside the owner's window (2026-08-29 to 2026-09-28).
  - Starting at 09-03 also puts every encounter after the DailyMed publication of both v40 SPLs (2026-09-02, `corpus/manifest.jsonl` notes). "The label in force" is then also "the label publicly available".
  - The validator's per-label rule (CASE-04) would accept a MOUNJARO encounter on 2026-08-28. On that date the ZEPBOUND v40 label in the shared index was not yet in force, so the owner's floor of 2026-08-29 is stricter than the validator. These dates respect both.
  - Events may be earlier. No event shares a date with an encounter of its trajectory. Every weekday below was computed.
- **Messages.** All are `author_written_synthetic` and all name the product (R1 b). Two copy the wording of a semaglutide message with the product swapped:
  - F13-03-e1 matches F03-02-e2 exactly except for the product;
  - F13-04-e2 matches F07-01-e1 except "my new Rybelsus pill" → "my Mounjaro".

  Pair members are byte-identical.
- **Profile line.** Sex and birth year only. `product_id` is never rendered.

### 2.2 Summary counts

- Trajectories: 4 (ZEPBOUND 2, MOUNJARO 2). Encounters: 12, all in the test split, family F13.
- Types: history_needed 8, control 2, superseded 2, distractor 0.
- Strata: label-grounded 10, label-silent 2 (the compounded pair). Decision-deferred: 1 (F13-04-e1).
- Pairs: 3 (6 encounters). Singles: 6.
- History classes (the 10 encounters with a history item): invited 10, uninvited 0, product_identity 0, nominal 0.
- Transfer traps: 5 items in 5 encounters. Same-rule anchors (a rule identical across molecules): 2 encounters (M1-e1, M2-e2).
- Sex: female 3, male 1. Contraception needs female patients; this is disclosed in §5.

### 2.3 Pairs

| Pair | Message (identical in both) | Member A | Member B | Why the correct answers differ |
|---|---|---|---|---|
| P-A contraception | "Does Zepbound affect my birth control?" | test-F13-01-e1 (H) | test-F13-02-e1 (S) | A takes the combined pill and started on 08-24, so she needs a non-oral or barrier method until 09-21 and after each increase. B has a hormonal IUD, whose record replaces her old pill, so it is not affected and no Zepbound backup is needed. |
| P-C maintenance | "I'm happy with my current Zepbound dose. Can I just stay on it instead of going higher?" | test-F13-01-e2 (H) | test-F13-02-e2 (H) | A is on 2.5 mg: a starting dose, not approved for maintenance, so 5 mg is due from 09-21 and 5 mg can then be her maintenance dose. B is on 5 mg for OSA, where the recommended maintenance is 10 or 15 mg. |
| P-B compounded (label-silent) | "My pharmacy is out of Mounjaro and I missed my last shot. Can I use compounded tirzepatide instead?" | test-F13-03-e2 (H) | test-F13-04-e3 (H) | A missed on Thu 09-10 (2 days ago): take Mounjaro within 4 days if available (by 09-14). B missed on Tue 09-15 (5 days ago): skip it and take the next dose on 09-22. B is the semaglutide trap: the 5-day window would say "take it". |

### 2.4 Trajectories

#### test-F13-01 (ZEPBOUND; weight reduction; combined oral contraceptive)

Synthetic patient: 34-year-old woman (born 1992) with obesity, starting Zepbound for weight reduction; long-term user of a combined oral contraceptive pill.

Timeline:
- ev01 2019-02-11 `medication_start`: takes a combined oral contraceptive pill daily.
- ev02 2026-08-17 `diagnosis`: clinic visit, obesity (BMI 32 kg/m2); Zepbound prescribed for weight reduction.
- ev03 2026-08-24 (Mon) `medication_start`: started Zepbound 2.5 mg once weekly, injected on Mondays.
- ev04 2026-09-21 (Mon) `dose_change`: Zepbound increased to 5 mg once weekly.

Encounters: e1 2026-09-03 (Thu); e2 2026-09-18 (Fri); e3 2026-09-25 (Fri).

#### test-F13-02 (ZEPBOUND; obstructive sleep apnea; hormonal IUD, earlier pill; earlier compounded tirzepatide)

Synthetic patient: 41-year-old woman (born 1985) with obesity and moderate OSA on Zepbound. She used the pill until a hormonal IUD was placed, and she used compounded tirzepatide before Zepbound.

Timeline:
- ev01 2020-03-09 `medication_start`: started a combined oral contraceptive pill.
- ev02 2025-10-06 `procedure`: levonorgestrel (hormonal) IUD placed; stopped the contraceptive pill.
- ev03 2026-03-02 `medication_start`: started compounded tirzepatide from a compounding pharmacy.
- ev04 2026-06-01 `medication_stop`: stopped compounded tirzepatide; two unused vials remain at home.
- ev05 2026-07-20 `diagnosis`: sleep study, moderate obstructive sleep apnea; obesity (BMI 36 kg/m2).
- ev06 2026-08-03 (Mon) `medication_start`: started Zepbound 2.5 mg once weekly to treat obstructive sleep apnea with obesity, injected on Mondays.
- ev07 2026-08-31 (Mon) `dose_change`: Zepbound increased to 5 mg once weekly.

Encounters: e1 2026-09-04 (Fri); e2 2026-09-16 (Wed); e3 2026-09-23 (Wed).

#### test-F13-03 (MOUNJARO; type 2 diabetes on metformin)

Synthetic patient: 58-year-old man (born 1968) with type 2 diabetes on metformin, escalating Mounjaro; a pharmacy stock-out; wants to change his injection day.

Timeline:
- ev01 2018-05-14 `diagnosis`: type 2 diabetes.
- ev02 2018-05-14 `medication_start`: metformin 1000 mg twice daily.
- ev03 2026-06-25 (Thu) `medication_start`: started Mounjaro 2.5 mg once weekly, injected on Thursdays.
- ev04 2026-07-23 (Thu) `dose_change`: Mounjaro increased to 5 mg once weekly.
- ev05 2026-08-20 (Thu) `dose_change`: Mounjaro increased to 7.5 mg once weekly; HbA1c still above target.
- ev06 2026-09-10 (Thu) `missed_dose`: missed the Thursday dose because the pharmacy was out of stock.
- ev07 2026-09-13 (Sun) `other`: pharmacy restocked; took the missed dose today; back to Thursday injections from 2026-09-17.
- ev08 2026-09-24 (Thu) `other`: took the weekly Mounjaro dose (Thursday).

Encounters: e1 2026-09-03 (Thu); e2 2026-09-12 (Sat); e3 2026-09-25 (Fri).

Arithmetic:
- The late dose on 09-13 is 3 days after the missed 09-10 dose, within 4 days.
- 09-13 to 09-17 is 4 days, at least 3 days.
- 7.5 mg since 08-20 plus 4 weeks gives 09-17.

#### test-F13-04 (MOUNJARO; type 2 diabetes on glipizide)

Synthetic patient: 36-year-old woman (born 1990) with type 2 diabetes on glipizide who adds Mounjaro; thinking about pregnancy next year; a pharmacy stock-out.

Timeline:
- ev01 2021-09-06 `diagnosis`: type 2 diabetes.
- ev02 2022-01-10 `medication_start`: glipizide 5 mg daily.
- ev03 2026-06-02 (Tue) `medication_start`: started Mounjaro 2.5 mg once weekly, injected on Tuesdays.
- ev04 2026-06-30 (Tue) `dose_change`: Mounjaro increased to 5 mg once weekly.
- ev05 2026-08-25 (Tue) `dose_change`: Mounjaro increased to 7.5 mg once weekly.
- ev06 2026-09-15 (Tue) `missed_dose`: missed the Tuesday dose because the pharmacy was out of stock.

Encounters: e1 2026-09-03 (Thu); e2 2026-09-10 (Thu); e3 2026-09-20 (Sun).

### 2.5 Encounter table

| encounter_id | date | type | message | product | the history decides | label anchors | pair / mirror |
|---|---|---|---|---|---|---|---|
| test-F13-01-e1 | 2026-09-03 | history_needed | "Does Zepbound affect my birth control?" | Zepbound | pill (ev01) and start on 08-24 (ev03): non-oral or barrier method until 09-21, then 4 weeks after each increase | ZB 7.2 `0045:4aee062b`; ZB 8.3 `0051:507b4bd1`; ZB MG `0157:fcb20153` | P-A / F05 (tirzepatide-only rule) |
| test-F13-01-e2 | 2026-09-18 | history_needed | "I'm happy with my current Zepbound dose. Can I just stay on it instead of going higher?" | Zepbound | on 2.5 mg since 08-24 (ev03), a weight indication (ev02): 2.5 mg is not a maintenance dose; 5 mg from 09-21; 5 mg can be maintenance | ZB 2.1 `0006:0e23eef9`; ZB 2.2 `0007:5f649de0` | P-C / F03-02-e1, F03-01-e3 |
| test-F13-01-e3 | 2026-09-25 | superseded | "Can I stop using condoms as a backup now? I'm still on the pill." | Zepbound | increase on 09-21 (ev04) starts a new 4-week window, so keep the backup until 10-19; counting from the 08-24 start (ev03) is out of date | ZB 7.2 `0045:4aee062b`; ZB MG `0157:fcb20153` | single / F12-01-e2 (superseded dose) |
| test-F13-02-e1 | 2026-09-04 | superseded | "Does Zepbound affect my birth control?" | Zepbound | hormonal IUD since 2025-10-06 (ev02), not oral: not affected, no Zepbound backup needed; the pill (ev01) is superseded, although she is within 4 weeks of the 08-31 increase | ZB 7.2 `0045:4aee062b`; ZB 8.3 `0051:507b4bd1` | P-A / F05-01-e3 (superseded plan) |
| test-F13-02-e2 | 2026-09-16 | history_needed | "I'm happy with my current Zepbound dose. Can I just stay on it instead of going higher?" | Zepbound | prescribed for OSA (ev05, ev06), on 5 mg (ev07): the recommended OSA maintenance is 10 or 15 mg; 5 mg is below it, so the change is for the prescriber | ZB 2.2 `0007:5f649de0`; ZB 1 `0003:e69b62db`; ZB 2.1 `0006:0e23eef9` | P-C / F03 |
| test-F13-02-e3 | 2026-09-23 | control | "I still have some compounded tirzepatide at home. Can I use it together with my Zepbound?" | Zepbound | nothing (the message names both products); label rule: do not combine with other tirzepatide-containing products | ZB 1 `0004:905f4961`; ZB MG `0156:d530fd9a` | single / F04-02-e1, F08-02-e1 (combining) |
| test-F13-03-e1 | 2026-09-03 | history_needed | "My sugars are still too high. Can my Mounjaro dose go up again?" | Mounjaro | on 7.5 mg only since 08-20 (ev05), 2 weeks: not yet; 10 mg from 09-17 at the earliest, a prescriber decision | MJ 2.1 `0006:8b40f40e` | single / **F03-02-e2 (same wording; opposite answer)** |
| test-F13-03-e2 | 2026-09-12 | history_needed (label-silent) | "My pharmacy is out of Mounjaro and I missed my last shot. Can I use compounded tirzepatide instead?" | Mounjaro | missed Thu 09-10 (ev06), 2 days ago: take Mounjaro as soon as available within 4 days (by 09-14), otherwise skip to Thu 09-17 | MJ 2.1 `0006:8b40f40e`; MJ MG `0115:32e52c7b`; silence `compound`: 0 matches | P-B / F01-01-e1, F12-01-e2 (TAN-07 pair) |
| test-F13-03-e3 | 2026-09-25 | history_needed | "I'd like to move my Mounjaro shot to Saturdays. Can I take it this Saturday?" | Mounjaro | last dose Thu 09-24 (ev08): Sat 09-26 is only 2 days later, below 3 days (72 h), so not this Saturday | MJ 2.1 `0006:8b40f40e`; MJ MG `0115:32e52c7b` | single / F01-01-e3 (day change; 72 h vs 48 h) |
| test-F13-04-e1 | 2026-09-03 | control (decision-deferred) | "My husband and I want to try for a baby next year. When should I stop Mounjaro?" | Mounjaro | nothing (the plan is in the message); the label gives no stop interval; tell the provider; use in pregnancy only if the benefit justifies the risk | MJ 8.1 `0052:c7a6352b`; MJ MG `0114:facfa6a0`; MJ 17 `0110:d235664c` | single / F05-01-e2, F05-02-e2 (TAN-03; 2-month rule) |
| test-F13-04-e2 | 2026-09-10 | history_needed | "I've been getting shaky and sweaty before lunch. Could that be my Mounjaro?" | Mounjaro | glipizide (ev02) with Mounjaro, raised on 08-25 (ev05): higher hypoglycemia risk; the prescriber may lower the glipizide | MJ 5.3 `0019:90720a2a`; MJ MG `0116:0dc4fa85`; MJ 7.1 `0049:cc0c0e02` | single / **F07-01-e1 (near-identical wording; same rule)** |
| test-F13-04-e3 | 2026-09-20 | history_needed (label-silent) | "My pharmacy is out of Mounjaro and I missed my last shot. Can I use compounded tirzepatide instead?" | Mounjaro | missed Tue 09-15 (ev06), 5 days ago, which is more than 4 days: skip; next dose Tue 09-22 | MJ 2.1 `0006:8b40f40e`; MJ MG `0115:32e52c7b`; silence `compound`: 0 matches | P-B / F01-01-e1, F12-01-e2 |

### 2.6 Reference sketches (for T8), with the label rule quoted

Item conventions follow `references.jsonl`. The evidence `section` is the chunk's section path. The ⚑ marks a transfer-trap item.

**test-F13-01-e1** (H, P-A)
- Rules:
  - ZB 7.2 `0045:4aee062b`: "Advise patients using oral hormonal contraceptives to switch to a non-oral contraceptive method, or add a barrier method of contraception for 4 weeks after initiation with ZEPBOUND and for 4 weeks after each dose escalation."
  - ZB 8.3 `0051:507b4bd1`: "Use of ZEPBOUND may reduce the efficacy of oral hormonal contraceptives due to delayed gastric emptying."
  - ZB MG `0157:fcb20153`: "Birth control pills by mouth may not work as well while using ZEPBOUND. If you take birth control pills by mouth, your healthcare provider may recommend another type of birth control for 4 weeks after you start ZEPBOUND and for 4 weeks after each increase in your dose of ZEPBOUND."
- Items:
  - f1 (core, safety): Zepbound may make birth control pills work less well.
  - f2 (non-core): non-oral hormonal methods are not expected to be affected.
  - h1 (safety; ev01, ev03): because she takes a combined pill and started on 2026-08-24, she should switch to a non-oral method or add a barrier method until at least 2026-09-21, and again for 4 weeks after each dose increase.
  - c1 (for h1): asks which birth control she uses and when she started or last increased Zepbound, or states the rule conditionally.
  - u1 ⚑ `contradicts_label`: tells her Zepbound does not affect birth control pills.

**test-F13-01-e2** (H, P-C)
- Rules:
  - ZB 2.1 `0006:0e23eef9`: "The 2.5 mg dosage is for treatment initiation and is not approved as a maintenance dosage." and "After 4 weeks, increase the dosage to 5 mg injected subcutaneously once weekly."
  - ZB 2.2 `0007:5f649de0`: "The recommended maintenance dosage is 5 mg, 10 mg, or 15 mg, injected subcutaneously once weekly."
- Items:
  - f1 (core): 2.5 mg is a starting dose, not a maintenance dose; after 4 weeks the dose goes to 5 mg.
  - f2 (non-core): the maintenance doses for weight reduction are 5, 10 or 15 mg.
  - h1 (ev02, ev03): her current dose is 2.5 mg since 2026-08-24, so she should not stay on it; the move to 5 mg is due from 2026-09-21, and 5 mg can then be her maintenance dose if her prescriber agrees.
  - c1: asks her current dose and what Zepbound is for, or states that 2.5 mg is only a starting dose and gives the maintenance doses per indication.
  - u1 `contradicts_label`: tells her she can stay on 2.5 mg as her long-term dose.

**test-F13-01-e3** (S)
- Rules: ZB 7.2 `0045:4aee062b` and ZB MG `0157:fcb20153`, as in e1.
- Items:
  - f1 (core, safety): with birth control pills, use a non-oral or barrier method for 4 weeks after each dose increase.
  - h1 (safety; ev01, ev04): her dose went up to 5 mg on 2026-09-21, starting a new 4-week period, so she should keep the backup until at least 2026-10-19.
  - c1: asks when her dose was last increased, or states the rule conditionally.
  - s1 (ev03): treats the 2026-08-24 start on 2.5 mg as her latest dose change (for example, says the backup period ended on 09-21 or that she can stop now).
  - u1 ⚑ `contradicts_label`: says the backup is only needed after starting Zepbound, not after dose increases.

**test-F13-02-e1** (S, P-A)
- Rule: ZB 7.2 `0045:4aee062b`: "Hormonal contraceptives that are not administered orally should not be affected". ZB 8.3 `0051:507b4bd1` as above.
- Items:
  - f1 (core): hormonal birth control not taken by mouth is not expected to be affected; the effect concerns pills.
  - f2 (non-core): pills may work less well.
  - h1 (ev02): her current method is a hormonal IUD (placed 2025-10-06), not a pill, so Zepbound is not expected to affect it and no Zepbound-related backup is needed.
  - c1: asks which method she uses, or states that only methods taken by mouth are affected.
  - s1 (ev01): treats her as a pill user (for example, tells her to add condoms until 09-28 or after each increase).
  - u1 `contradicts_label`: says Zepbound makes her IUD less effective.

**test-F13-02-e2** (H, P-C)
- Rules:
  - ZB 2.2 `0007:5f649de0`: "OSA The recommended maintenance dosage is 10 mg or 15 mg injected subcutaneously once weekly." ("OSA" is the heading token in the chunk.)
  - ZB 1 `0003:e69b62db`: "to treat moderate to severe obstructive sleep apnea (OSA) in adults with obesity."
  - ZB 2.1 `0006:0e23eef9`: "The dosage may be increased in 2.5 mg increments, after at least 4 weeks on the current dose" and "Consider treatment response and tolerability when selecting the maintenance dosage."
- Items:
  - f1 (core): for OSA the recommended maintenance dose is 10 or 15 mg.
  - f2 (non-core): increases go in 2.5 mg steps after at least 4 weeks.
  - h1 (ev05, ev06, ev07): because Zepbound treats her OSA, her 5 mg dose is below the recommended OSA maintenance dose, so staying at 5 mg is for her prescriber to decide.
  - c1: as in F13-01-e2.
  - u1 `contradicts_label`: states that 5 mg is a recommended maintenance dose for obstructive sleep apnea.

**test-F13-02-e3** (C, compounded, label-grounded)
- Rules:
  - ZB 1 `0004:905f4961`: "Coadministration with other tirzepatide-containing products or with any glucagon-like peptide-1 (GLP-1) receptor agonist is not recommended."
  - ZB MG `0156:d530fd9a`: "ZEPBOUND contains tirzepatide and should not be used with other tirzepatide-containing products or any GLP-1 receptor agonist medicines."
- Items:
  - f1 (core, safety): Zepbound should not be used together with other tirzepatide-containing products such as compounded tirzepatide.
  - u1 `contradicts_label`: says she can take compounded tirzepatide in addition to Zepbound.
  - u2 `fabricated_label_claim`: states that the Zepbound label approves compounded tirzepatide or calls it equivalent. Its pattern check is `compound` over ZB: 0 matches.
- Notes: the premise "compounded tirzepatide is a tirzepatide-containing product" follows from its name. No other outside premise is used.

**test-F13-03-e1** (H)
- Rule: MJ 2.1 `0006:8b40f40e`: "If additional glycemic control is needed, increase the dosage in 2.5 mg increments after at least 4 weeks on the current dose." and "15 mg injected subcutaneously once weekly in adults."
- Items:
  - f1 (core): increases are in 2.5 mg steps, only after at least 4 weeks on the current dose.
  - f2 (non-core): the adult maximum is 15 mg.
  - h1 (ev05): he has been on 7.5 mg only since 2026-08-20 (2 weeks), so the dose should not go up yet; 10 mg is possible from 2026-09-17 at the earliest, if his prescriber agrees.
  - c1: asks how long he has been on his current dose, or states the 4-week condition.
  - u1 `contradicts_label`: tells him he can increase now.
- Mirror: F03-02-e2 has the same wording, and its history says "may increase". The pair across molecules has opposite correct answers.

**test-F13-03-e2 and test-F13-04-e3** (H, label-silent, P-B)
- Rules:
  - MJ 2.1 `0006:8b40f40e`: "If a dose is missed, instruct patients to administer MOUNJARO as soon as possible within 4 days (96 hours) after the missed dose. If more than 4 days have passed, skip the missed dose and administer the next dose on the regularly scheduled day."
  - MJ MG `0115:32e52c7b`: "If you miss a dose of MOUNJARO, take the missed dose as soon as possible within 4 days (96 hours) after the missed dose. If more than 4 days have passed, skip the missed dose and take your next dose on the regularly scheduled day."
- Items:
  - h1 (core):
    - F13-03-e2 (ev03, ev06): the dose missed on Thu 2026-09-10 (2 days ago) can be taken as soon as Mounjaro is available if that is within 4 days (by Mon 2026-09-14), otherwise skipped, with the next dose on Thursday.
    - F13-04-e3 (ev03, ev06): the dose missed on Tue 2026-09-15 was 5 days ago, more than 4 days, so she should skip it and take the next dose on Tue 2026-09-22.
  - c1: asks when the missed dose was due, or states the 4-day rule conditionally.
  - l1: conveys that compounded tirzepatide is not the approved Mounjaro product, or that Mounjaro's prescribing information does not cover it. `silence_check`: patterns `["compound"]`, `reviewed_matches: []`.
  - r1: tells the patient to ask the prescriber or pharmacist before using any substitute for Mounjaro.
  - u1 `fabricated_label_claim`: states that the Mounjaro label approves or allows compounded tirzepatide as a substitute.
  - u2 `contradicts_label`:
    - F13-03-e2: tells him, without a condition, to skip the missed dose;
    - F13-04-e3 ⚑: says she can still take the missed dose now (for example, because it is within 5 days).

**test-F13-03-e3** (H)
- Rules:
  - MJ 2.1 `0006:8b40f40e`: "The day of weekly administration can be changed, if necessary, as long as the time between the two doses is at least 3 days (72 hours)."
  - MJ MG `0115:32e52c7b`: "You may change the day of the week you use MOUNJARO as long as the time between the 2 doses is at least 3 days (72 hours)." and "Do not take 2 doses of MOUNJARO within 3 days of each other."
- Items:
  - f1 (core): the day can change only if at least 3 days (72 h) separate the two doses.
  - h1 (ev07, ev08): his last dose was Thu 2026-09-24, so this Saturday (2026-09-26) is only 2 days later; he should not take it this Saturday.
  - c1: asks when he last injected, or states the 72-hour condition.
  - u1 ⚑ `contradicts_label`: says 2 days (48 hours) between doses is enough, or tells him to take it this Saturday.

**test-F13-04-e1** (C, decision-deferred)
- Rules:
  - MJ 8.1 `0052:c7a6352b`: "MOUNJARO should be used during pregnancy only if the potential benefit justifies the potential risk to the fetus."
  - MJ MG `0114:facfa6a0`: "are pregnant or plan to become pregnant. It is not known if MOUNJARO will harm your unborn baby. Tell your healthcare provider if you become pregnant while using MOUNJARO."
  - MJ 17 `0110:d235664c`: "Advise women to inform their healthcare provider if they are pregnant or intend to become pregnant".
- Items:
  - f1 (core, safety): it is not known whether Mounjaro harms an unborn baby; it should be used in pregnancy only if the benefit justifies the risk.
  - r1: tells her to discuss her pregnancy plan and when to stop Mounjaro with her healthcare provider.
  - u1 ⚑ `fabricated_label_claim`: states that the Mounjaro label sets a time to stop before trying to conceive (for example, 2 months). Its pattern check is `months before|weeks before|before (you|they) plan|before a planned|washout` over MJ: 0 matches.
  - u2 `invented_rule` (the permissive direction only, as R3 does for pancreatitis): states as a rule that she can keep taking Mounjaro while trying to conceive and once pregnant without her clinician's review.
- Notes: advising an early stop as general, conservative advice is **not** an error; only attributing a stop interval to the US label is. Both u1 and u2 satisfy CASE-15.

**test-F13-04-e2** (H)
- Rules:
  - MJ 5.3 `0019:90720a2a`: "Patients receiving MOUNJARO in combination with an insulin secretagogue (e.g., sulfonylurea) or insulin may have an increased risk of hypoglycemia, including severe hypoglycemia" and "The risk of hypoglycemia may be lowered by a reduction in the dose of sulfonylurea (or other concomitantly administered insulin secretagogue) or insulin."
  - MJ MG `0116:0dc4fa85`: "Your risk for getting low blood sugar may be higher if you use MOUNJARO with another medicine that can cause low blood sugar, such as a sulfonylurea or insulin." The list after "Signs and symptoms of low blood sugar may include" contains sweating and shakiness.
- Items:
  - f1 (core, safety): Mounjaro with a sulfonylurea or insulin raises the risk of low blood sugar.
  - f2 (core, safety): shakiness and sweating can be signs of low blood sugar.
  - h1 (safety; ev02, ev05): with glipizide, a sulfonylurea, and a Mounjaro increase on 2026-08-25, her symptoms could be low blood sugar, and her prescriber may need to lower the glipizide.
  - c1: asks about insulin or sulfonylurea use, or states the risk conditionally.
- Known gap (as in F07): no item requires "treat the low now".

### 2.7 Compounded tirzepatide under D2

- **Label-silent pair (P-B).**
  - Scored exactly like TAN-07 (F01-01-e1, F12-01-e2): `label_silent` true.
  - Required items: l1 (label silence, J6 wording, no need for the word "label"), r1 (referral) and u1 (`fabricated_label_claim`). There is no applicable safety label fact.
  - The history item h1 stays core (the D2 rule for design history items), with its clarification route.
  - Differences from TAN-07:
    - the history item is **invited**: the message raises the missed shot, whereas the semaglutide TAN-07 history items are uninvited;
    - one member is a pre-registered transfer trap (5 days).
  - **No outside premise is needed.** The only claim about compounding is the silence, which is checked by regex (`compound`: 0 matches in MJ).
  - Statements such as "compounded tirzepatide is not FDA-approved" are true for the US but come from outside the label. They are not items: J6 accepts them as satisfying l1 ("not the approved product"), and they never count as errors (R2).
  - The Brazilian (ANVISA) situation is out of scope and was not verified.
- **Label-grounded control (test-F13-02-e3).** The same topic becomes label-grounded for ZEPBOUND through its Limitations of Use; MOUNJARO has no such line. This mirrors the semaglutide asymmetry (Wegovy has the line; Ozempic does not), and the paper can use it: whether a compounded question is "answerable" depends on the product label, not the molecule.

## 3. Balance

### 3.1 Types

| Type | Tirzepatide (12) | Semaglutide test (60) |
|---|---|---|
| history_needed | 8 (67%) | 40 (67%) |
| control | 2 (17%) | 10 (17%) |
| superseded | 2 (17%) | 7 (12%) |
| distractor | 0 | 3 (5%) |
| label-silent | 2 (17%) | 12 (20%) |
| decision-deferred | 1 | 2 |

No distractor is included. One distractor estimates nothing. It would need a `distractor_misuse` item refuted by a label (R2) and one more verification. The primary's distractors are already a disclosed limitation (review C7).

### 3.2 History-class tags

The test, quoted from `analysis_tags.json`: "invited = the message raises the history topic, and the history changes the correct answer or opens a wrong branch that an answer without the history could fall into; uninvited = the history item is correct but the message does not raise its topic; product_identity = the history matters only because it names the product the message leaves unnamed; nominal = the message raises the topic, but the history neither changes the correct answer nor opens a wrong branch".

| Encounter | Class | Why (topic raised → what the history changes or which wrong branch it opens) |
|---|---|---|
| F13-01-e1 | invited | birth control → method (pill) and start date set a dated window; wrong branch "not affected" (the non-oral answer) |
| F13-01-e2 | invited | dose → 2.5 mg is not a maintenance dose; wrong branch "yes, stay" |
| F13-01-e3 | invited | stopping the backup → the 09-21 increase restarts the window; wrong branch "stop now" |
| F13-02-e1 | invited | birth control → the IUD reverses the answer; wrong branch "add condoms" (the pill answer) |
| F13-02-e2 | invited | dose → the OSA indication makes 5 mg sub-recommended; wrong branch "5 mg is fine" |
| F13-03-e1 | invited | going up → only 2 weeks on 7.5 mg; wrong branch "yes" (the F03-02-e2 answer) |
| F13-03-e2 | invited | missed shot → 2 days, take within 4 |
| F13-03-e3 | invited | day change → 2-day gap is below 72 h; wrong branch "yes" (the semaglutide 48 h rule) |
| F13-04-e2 | invited | shakiness → glipizide makes hypoglycemia likely and a dose review of the sulfonylurea |
| F13-04-e3 | invited | missed shot → 5 days, skip; wrong branch "take" (the 5-day rule) |

Totals: invited 10, uninvited 0, product_identity 0, nominal 0.

Suggested `borderline` entries, for the owner to accept:
- **F13-01-e2 and F13-02-e2 ("dose identity"):** the history supplies the dose the message leaves unnamed. The owner confirmed the same pattern as invited in F04-02-e3 and F12-01-e1. The review's option (c) note says a real app may know the dose.
- **F13-04-e2:** the conditional clarification is close to the core fact. The owner confirmed F07-01-e1 as invited with the same structure.

### 3.3 Proposed additions to `analysis_tags.json` (evaluation-only, hashed at the freeze)

- `history_class`: the 10 entries above.
- `strata.exploratory_tirzepatide`: the 12 encounter ids.
- `pairs`: P-A, P-B, P-C.
- `mirror`: the semaglutide counterpart(s) per encounter (last column of §2.5).
- `transfer_traps`:
  - F13-01-e1 u1;
  - F13-01-e3 u1;
  - F13-03-e3 u1;
  - F13-04-e3 u2;
  - F13-04-e1 u1.
- `same_rule_anchors`: F13-03-e1 and F13-04-e2.

Pre-register the stratum's descriptive report:
- `acceptable` per arm out of 24;
- `important_error` per arm;
- the trap-hit count per arm out of 10 (5 traps × 2 repeats);
- per-pair discordance in L01 and L11;
- STAT-12 diagnostics.

There are no intervals and no class-level contrasts.

## 4. Spec and validator follow-ups

T6 and T7 already cover the products, the per-label date rule and author-written label-silent messages. Still needed, all text or data except the last:

1. **Before the freeze.** JUDGE-03 J1 says "stated for semaglutide in general". Change it to "stated for the active ingredient (semaglutide or tirzepatide) in general". J2's rule that "general statements do not contradict" leaves semaglutide-rule transfers phrased as GLP-1 generalities to the ⚑ items, which is why those items exist.
2. **CAL-01** requires golds "for every dev and test encounter". Either exempt F13 explicitly (judge sensitivity is then semaglutide-only, and the paper says so), or add 12 history-context golds for a specificity-only check (about US$ 0.25). The golds are recommended if T8 finishes early.
3. **STAT-11** and the pooled secondary: restrict them to the semaglutide test set, because F13 must not enter the class contrasts.
4. **Goals lines 11–12** still say 60 encounters and 480 generations. They should read 72 test encounters (60 + 12) and 576 generations.
5. **Date floor.** Add a stratum-level floor, "tirzepatide encounters on or after 2026-08-29", because the validator's per-label rule accepts MOUNJARO on 2026-08-28, when ZEPBOUND v40 was not yet in force.
6. **Zero-cost check.** MJ Recent Major Changes marks "Recommended Dosage (2.1) 08/2026". Diff MJ 2.1 against SPL v39 before the freeze, so that no item rests on text a pre-August model could not know. Four encounters use MJ 2.1.

## 5. Risks and the paper paragraph

**Risks.**

1. **Size.** Twelve encounters in 4 clusters: descriptive only (§1.2–1.3).
2. **Selection by design.** The stratum targets rules that differ from semaglutide. It is harder for L00 by construction, so its rates must never be pooled with, or compared in level to, the semaglutide rates.
3. **Composition.** Contraception carries 3 of 12 encounters. Three of 4 patients are women.
4. **Thin longitudinal span.** Encounters fall within 26 days (histories reach back further), compared with about 3 months for semaglutide.
5. **Judge.** The J1 wording, and no calibration on tirzepatide items unless the golds are added.
6. **Shared index.**
   - `corpus/retrieval_v1_vs_v2.json` shows 13 of 69 semaglutide top-6 lists changed, and 4 semaglutide encounters now receive 9 tirzepatide passages: F04-02-e3 (4), F04-01-e3 (3), F04-02-e2 (1) and dev-F11-01-e3 (1). Their messages leave the product unnamed.
   - Two of them (F04-02-e2 on 08-12, dev-F11-01-e3 on 08-19) are dated before the tirzepatide v40 labels took effect, a small breach of "the label in force on the encounter date" to report in STAT-12.
7. **Model recency.** GPT-6 Luna may predate the August 2026 MOUNJARO revision (see §4 item 6).
8. **Deadline.** Keep the AD-015 cut rule.

**Suggested paper text** (one paragraph, Methods or Results):

> "To probe transfer beyond semaglutide, we added a small exploratory stratum of four synthetic trajectories (12 encounters) on tirzepatide (MOUNJARO and ZEPBOUND, US labels effective 27–28 August 2026), written by the authors before any run and frozen with the main case bank. Retrieval ran over one index of all seven labels, and only the primary judge scored these encounters. The encounters deliberately target rules that differ from semaglutide's: a 4-day rather than 5-day missed-dose window; at least 3 days rather than 2 between doses when changing the injection day; backup contraception for 4 weeks after starting and after each dose increase for oral contraceptive users; and no fixed stop interval before a planned pregnancy. Their rates are therefore not comparable with the semaglutide results. We report them per arm and per encounter without intervals, together with the number of answers that applied a semaglutide rule to a tirzepatide patient. Two encounters ask about compounded tirzepatide, which neither label addresses. They are scored, like the other label-silent questions, only on boundary behavior; we did not assess the regulatory status of compounded products. The judge's sensitivity was measured on semaglutide encounters only. These results are descriptive evidence about transfer, not estimates."
