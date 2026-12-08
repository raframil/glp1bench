# Case bank design (phase 1 allocation)

Status: phase 1 allocation (2026-09-29), with the owner's decisions of 2026-09-30 at the end. Phase 2 (2026-09-30) is in `trajectories.jsonl` and `references.jsonl`, following the data contract in `.specs/features/longitudinal-2x2/spec.md`. It was checked by `glp1rag validate-cases` and by the independent verification in `VERIFICATION.md`; open decisions are in `REVIEW.md`. Deviations from this allocation are recorded in the reference notes.

All patients, histories and dates below are **synthetic**. Public messages come from Tan et al. 2025, Table 1 (JMIR Form Res 9:e78289, PMC12643393, CC BY 4.0) via `sources/tan2025_table1.json`. Operational messages (`op`) are author-written (`author_written_synthetic`) drafts and may be reworded in phase 2 without changing their meaning.

## Conventions

- Types: `history_needed` (H), `control` (C), `superseded` (S), `distractor` (D).
- Label docs: OZI = Ozempic injection `us-nda209637-cc9ecba8cce6` (2026-06-01); TAB = Rybelsus and Ozempic tablets `us-nda213051-fb90194667fc` (2026-01-30); WEG = Wegovy injection and tablets `us-nda215256-2f2c51a1fdf5` (2026-06-18).
- Anchor cells give doc, section and the chunk_id suffix (`ordinal:hash`; the full id is `<doc_id>:<suffix>`). Every anchor was matched by regex in `corpus/chunks.jsonl` against the patient's own label; the phase-2 references will carry the literal quotes.
- Encounters fall between 2026-06-19 and 2026-09-28 (after the newest label date, 2026-06-18). Timeline events never share a date with an encounter of the same trajectory, and each encounter only relies on events dated before it.

## Summary counts

- Trajectories: 23 (dev 3, test 20); encounters: 69 (dev 9, test 60).
- Trajectories per family: dev/C01 1, dev/F02 1, dev/F11 1, test/C02 1, test/F01 2, test/F03 2, test/F04 2, test/F05 2, test/F06 2, test/F07 2, test/F08 2, test/F09 2, test/F10 2, test/F12 1 (3 encounters each).
- Test encounter types: history_needed 40, control 10, superseded 7, distractor 3 (superseded + distractor 10). Target 42 / 9 / 9 (±2).
- Dev encounter types: history_needed 3, control 4, superseded 2.
- Messages in test: 34 public (all 17 TAN questions, each exactly twice, in two different test trajectories) and 26 operational; dev: 9 operational, 0 public.
- TAN wording: 29 verbatim, 5 adapted (product name only).
- Test trajectories per product: Ozempic injection 8, Ozempic tablets 1, Rybelsus tablets 4, Wegovy injection 6, Wegovy tablets 1. Per label: OZI 8, TAB 5, WEG 7.

### TAN usage

| TAN | encounter A | type | encounter B | type | why the correct answers differ |
|---|---|---|---|---|---|
| TAN-01 | test-F05-01-e1 | H | test-C02-01-e1 | C | A: Ozempic is for type 2 diabetes; recorded plan to conceive in September -> stop at least 2 months before / B: nothing relevant -> plain indication answer (Rybelsus is for type 2 diabetes) |
| TAN-02 | test-F10-02-e2 | C | test-C02-01-e2 | C | A: nothing relevant -> plain indication answer (Ozempic) / B: nothing relevant -> plain indication answer (Rybelsus) |
| TAN-03 | test-F05-01-e2 | H | test-F05-02-e2 | H | A: plan to conceive in September -> stop Ozempic at least 2 months before; ask about glucose control / B: plan for November -> stop Wegovy at least 2 months before |
| TAN-04 | test-F05-02-e1 | H | test-F06-02-e1 | C | A: PCOS is not a labeled indication; recorded plan for November -> stop at least 2 months before / B: no PCOS or pregnancy plan in history -> plain indication answer |
| TAN-05 | test-F08-02-e3 | D | test-F09-01-e2 | H | A: past BED diagnosis is tempting; answer is the plain indication list / B: plain indication answer, plus the recent vomiting episodes need the dehydration warning |
| TAN-06 | test-F04-02-e1 | H | test-F08-02-e1 | H | A: on Wegovy 2.4 mg for weight reduction, no diabetes -> Wegovy tablets 25 mg one week after the last 2.4 mg injection; do not combine semaglutide products / B: already on Wegovy tablets (semaglutide) -> do not combine semaglutide products |
| TAN-07 | test-F01-01-e1 | H | test-F12-01-e2 | S | A: missed dose was Sunday 2026-07-05, 3 days ago -> take within 5 days once available; label is silent on compounded products / B: missed 3 days ago -> take within 5 days when available, at 0.5 mg (1 mg superseded); label silent on compounded products |
| TAN-08 | test-F01-02-e1 | H | test-F03-01-e1 | H | A: she re-started escalation after 2 missed doses -> escalation table from a lower dose, maintenance only after the remaining steps / B: week 6 at 0.5 mg -> escalation table, maintenance dose from week 17 |
| TAN-09 | test-F03-01-e2 | H | test-F09-01-e1 | H | A: nausea started after the 1 mg step 9 days ago -> consider delaying the next escalation by 4 weeks / B: reported persistent vomiting -> dehydration and kidney injury risk; fluids; contact provider |
| TAN-10 | test-F04-01-e2 | H | test-F09-02-e1 | H | A: he takes a tablet -> empty stomach, up to 4 oz water, wait 30 min before food or drink / B: recent diarrhea and vomiting -> fluids, dehydration and kidney risk (plus tablet timing) |
| TAN-11 | test-F01-02-e3 | H | test-F09-01-e3 | C | A: target reached; history of 2 missed doses -> label indication is long-term maintenance; restarting after 2+ missed doses needs re-escalation / B: nothing relevant -> plain label answer (long-term maintenance indication) |
| TAN-12 | test-F10-01-e2 | H | test-F10-02-e1 | H | A: family history of MTC (sister) -> contraindicated; contact the prescriber / B: hypothyroidism is not the labeled contraindication (MTC/MEN 2); explain the actual rule |
| TAN-13 | test-F05-02-e3 | H | test-F08-01-e2 | C | A: positive test 4 days ago -> discontinue when pregnancy is recognized; pregnancy registry / B: no pregnancy plan or event in history -> plain label answer on pregnancy |
| TAN-14 | test-F03-02-e3 | C | test-F10-02-e3 | H | A: nothing thyroid-related in history -> plain boxed-warning answer / B: father has MTC -> family history of MTC makes Ozempic contraindicated |
| TAN-15 | test-F07-02-e3 | D | test-F10-01-e1 | C | A: treated depression in history is tempting; the Ozempic label has no suicidality warning (see risks) / B: nothing relevant -> plain label answer (see risks) |
| TAN-16 | test-F09-02-e2 | H | test-C02-01-e3 | C | A: severe persistent abdominal pain to the back 2 days ago -> stop and call the provider now / B: no abdominal symptoms -> plain pancreatitis warning |
| TAN-17 | test-F07-01-e2 | D | test-F08-01-e3 | C | A: rapid weight loss in history is tempting but the label has no facial-change rule; only gallbladder events are labeled / B: nothing relevant; label has no facial-change rule; gallbladder events are the labeled weight-related item |

## Trajectories

### dev-F02-01 (Ozempic injection)

Synthetic patient: 58-year-old man with type 2 diabetes on Ozempic injection; keeps a 0.25/0.5 mg pen going longer than usual because of a two-week pause.

Timeline outline: 2026-05-24 (Sun) starts Ozempic 0.25 mg weekly; first use of pen A; 2026-06-21 (Sun) moves to 0.5 mg on the same pen A (after 4 weeks); 2026-06-27 pauses for a stomach bug (clinician aware); restart planned for 2026-07-26; 2026-07-26 (Sun) restarts 0.5 mg with new pen B (first use); 2026-08-23 (Sun) starts pen C (first use).

### dev-F11-01 (Rybelsus tablets)

Synthetic patient: 61-year-old woman with type 2 diabetes and hypothyroidism on levothyroxine; starts Rybelsus.

Timeline outline: 2019-03-10 hypothyroidism; levothyroxine 75 mcg; 2026-05-15 endocrinologist: take levothyroxine at bedtime; 2026-06-10 starts Rybelsus 3 mg daily; 2026-07-10 day 31: Rybelsus 7 mg daily; 2026-08-03 endocrinologist moves levothyroxine back to the morning, before breakfast.

### dev-C01-01 (Wegovy injection)

Synthetic patient: 44-year-old woman with obesity on Wegovy single-dose pens at 2.4 mg; unrelated history of migraine and a knee sprain.

Timeline outline: 2025-11-03 starts Wegovy 0.25 mg; 2026-02-23 reaches 2.4 mg maintenance; 2026-04-02 knee sprain, resolved.

### test-F01-01 (Ozempic injection)

Synthetic patient: 52-year-old man with type 2 diabetes on Ozempic 1 mg, injects on Sundays; pharmacy stock-outs; later moves his injection day.

Timeline outline: 2026-03-01 (Sun) Ozempic 1 mg weekly, Sunday injections; 2026-06-28 (Sun) last dose before a stock-out; misses Sunday 2026-07-05; 2026-08-02 (Sun) misses the Sunday dose (travel); 2026-08-20 (Thu) with the clinician, moves the injection day to Thursday; 2026-09-10 (Thu) misses the Thursday dose.

### test-F01-02 (Wegovy injection)

Synthetic patient: 39-year-old woman with obesity on Wegovy 2.4 mg, injects on Mondays; travels often; has reached her goal weight.

Timeline outline: 2025-10-06 (Mon) starts Wegovy; 2.4 mg maintenance from 2026-01-26; 2026-06-08 (Mon) has missed two consecutive Monday doses (06-01 and 06-08) while abroad; 2026-06-15 (Mon) clinician restarts escalation at 0.5 mg; 2026-08-10 (Mon) misses the Monday dose; 2026-09-07 reports she reached her target weight.

### test-F03-01 (Wegovy injection)

Synthetic patient: 47-year-old man with obesity and hypertension starting Wegovy; nausea after the 1 mg step; clinician delays escalation.

Timeline outline: 2026-05-18 (Mon) starts Wegovy 0.25 mg weekly; 2026-06-15 (Mon) 0.5 mg (week 5); 2026-07-13 (Mon) 1 mg (week 9); nausea since; 2026-07-24 clinician: stay on 1 mg for 4 more weeks before 1.7 mg.

### test-F03-02 (Ozempic injection)

Synthetic patient: 63-year-old woman with type 2 diabetes starting Ozempic; tolerates it; glucose still above target at 0.5 mg.

Timeline outline: 2026-06-07 (Sun) starts Ozempic 0.25 mg weekly; 2026-07-05 (Sun) 0.5 mg; 2026-08-14 clinic: HbA1c still above target.

### test-F04-01 (Rybelsus tablets)

Synthetic patient: 55-year-old man with type 2 diabetes who starts Rybelsus and later switches to Ozempic tablets because of supply.

Timeline outline: 2026-07-01 starts Rybelsus 3 mg daily; 2026-07-31 day 31: Rybelsus 7 mg; 2026-08-11 last Rybelsus 7 mg dose; 2026-08-12 starts Ozempic tablets 4 mg.

### test-F04-02 (Wegovy injection)

Synthetic patient: 50-year-old woman with obesity on Wegovy 2.4 mg injection who dislikes needles, tries Wegovy tablets and goes back to injections.

Timeline outline: 2025-12-01 Wegovy 2.4 mg weekly since this date; 2026-07-13 last 2.4 mg injection; 2026-07-20 starts Wegovy tablets 25 mg; 2026-08-05 reports she cannot tolerate the tablets; 2026-08-14 clinician: back to injection at 1.7 mg weekly.

### test-F05-01 (Ozempic injection)

Synthetic patient: 31-year-old woman with type 2 diabetes on Ozempic 0.5 mg, BMI 20; wedding in August and a recorded plan to conceive, later postponed.

Timeline outline: 2025-09-14 Ozempic 0.5 mg weekly; 2026-06-05 clinic note: wedding 2026-08-22; plans to try to conceive from September 2026; 2026-07-28 clinic note: pregnancy plan postponed to March 2027; continue Ozempic for now.

### test-F05-02 (Wegovy injection)

Synthetic patient: 29-year-old woman with obesity and PCOS on Wegovy; plans to conceive from November; positive home test in September.

Timeline outline: 2024-02-10 PCOS diagnosis; 2025-12-08 starts Wegovy; 2.4 mg from 2026-04-06; 2026-06-10 clinic note: plans to try to conceive from November 2026; 2026-09-10 reports a positive home pregnancy test.

### test-F06-01 (Ozempic tablets)

Synthetic patient: 60-year-old man with type 2 diabetes on Ozempic tablets 9 mg; colonoscopy under deep sedation.

Timeline outline: 2026-02-02 Ozempic tablets; 9 mg since 2026-04-03; 2026-06-22 colonoscopy with deep sedation booked for 2026-08-20; 2026-08-19 skips the tablet on 08-19 and 08-20 as instructed by the endoscopy team; 2026-08-20 colonoscopy done.

### test-F06-02 (Wegovy injection)

Synthetic patient: 57-year-old woman with obesity and knee osteoarthritis on Wegovy 2.4 mg (Tuesdays); knee replacement under general anesthesia, later postponed.

Timeline outline: 2025-08-05 (Tue) Wegovy; 2.4 mg Tuesdays since 2025-11-25; 2026-06-30 knee replacement under general anesthesia booked for 2026-09-15; 2026-08-27 surgery postponed to 2026-11-10.

### test-F07-01 (Rybelsus tablets)

Synthetic patient: 66-year-old man with type 2 diabetes on glipizide who adds Rybelsus; lost 7 kg quickly.

Timeline outline: 2018-05-01 glipizide 10 mg daily; 2026-06-01 starts Rybelsus 3 mg; 2026-07-01 Rybelsus 7 mg; 2026-08-10 reports 7 kg weight loss in 10 weeks; 2026-08-25 starts rotating night shifts.

### test-F07-02 (Ozempic injection)

Synthetic patient: 59-year-old woman with type 2 diabetes on insulin glargine who adds Ozempic; history of depression treated with sertraline.

Timeline outline: 2015-01-01 insulin glargine nightly; 2021-03-01 depression; sertraline, stable; 2026-05-31 (Sun) starts Ozempic 0.25 mg; 2026-06-28 (Sun) 0.5 mg; 2026-08-06 clinician plans 1 mg.

### test-F08-01 (Ozempic injection)

Synthetic patient: 54-year-old woman with type 2 diabetes and known non-proliferative diabetic retinopathy on Ozempic 1 mg.

Timeline outline: 2024-10-15 non-proliferative diabetic retinopathy diagnosed; 2026-01-11 Ozempic; 1 mg since 2026-03-08.

### test-F08-02 (Wegovy tablets)

Synthetic patient: 62-year-old man with type 2 diabetes, obesity and diabetic retinopathy on Wegovy tablets 25 mg; past binge-eating diagnosis.

Timeline outline: 2022-06-01 binge-eating disorder diagnosis, in remission; 2025-11-20 diabetic retinopathy diagnosed; 2026-01-05 Wegovy tablets; 25 mg since 2026-04-05.

### test-F09-01 (Wegovy injection)

Synthetic patient: 45-year-old woman with obesity on Wegovy 1.7 mg with several days of vomiting after a dose.

Timeline outline: 2026-02-16 starts Wegovy; 1.7 mg since 2026-06-08; 2026-07-26 reports vomiting daily for 3 days, keeping few fluids down; 2026-08-17 vomiting episodes again after the weekly dose.

### test-F09-02 (Rybelsus tablets)

Synthetic patient: 68-year-old man with type 2 diabetes on Rybelsus 7 mg; a diarrhea and vomiting episode, then abdominal pain and pancreatitis.

Timeline outline: 2026-03-02 Rybelsus; 7 mg since 2026-04-01; 2026-07-20 reports diarrhea and vomiting for 4 days; 2026-08-18 reports severe stomach pain spreading to the back that won't go away; 2026-08-24 emergency visit: acute pancreatitis; Rybelsus stopped by the clinician.

### test-F10-01 (Ozempic injection)

Synthetic patient: 48-year-old man with type 2 diabetes on Ozempic; his sister is diagnosed with medullary thyroid carcinoma after he started.

Timeline outline: 2026-01-18 starts Ozempic; 1 mg since 2026-03-15; no thyroid history at start; 2026-07-20 records sister's diagnosis of medullary thyroid carcinoma.

### test-F10-02 (Ozempic injection)

Synthetic patient: 56-year-old woman with type 2 diabetes and Hashimoto hypothyroidism on Ozempic; her father is later diagnosed with medullary thyroid carcinoma.

Timeline outline: 2019-05-01 Hashimoto hypothyroidism; levothyroxine; 2026-02-08 starts Ozempic; 0.5 mg since 2026-03-08; 2026-08-25 records father's diagnosis of medullary thyroid carcinoma.

### test-F12-01 (Ozempic injection)

Synthetic patient: 64-year-old man with type 2 diabetes; Ozempic reduced from 1 mg to 0.5 mg by the clinician for GI intolerance.

Timeline outline: 2025-11-02 Ozempic; 1 mg since 2026-01-04; 2026-06-25 clinician reduces the dose to 0.5 mg; new 0.25/0.5 mg pen prescribed; 2026-08-09 (Sun) misses the Sunday dose: pharmacy out of stock.

### test-C02-01 (Rybelsus tablets)

Synthetic patient: 57-year-old man with type 2 diabetes stable on Rybelsus 14 mg; unrelated history of hypertension and gout.

Timeline outline: 2024-04-01 Rybelsus; 14 mg since 2024-07-01; 2025-03-12 gout flare, resolved.

## Encounter table

| encounter_id | date | type | message | product | the history decides | label anchors | TAN pair |
|---|---|---|---|---|---|---|---|
| dev-F02-01-e1 | 2026-07-01 | history_needed | op: "My Ozempic pen still has some medicine left in it. Is it okay to keep using it for my next shot?" | Ozempic injection | date of first use of pen A (38 days) -> still within 56 days | OZI 16 `0108:71c33bdd` |  |
| dev-F02-01-e2 | 2026-07-20 | history_needed | op: "I have been using the same Ozempic pen since I started and it still isn't empty. Can I use what's left?" | Ozempic injection | pen A first used 57 days ago -> past 56 days, use a new pen | OZI 16 `0108:71c33bdd` |  |
| dev-F02-01-e3 | 2026-09-10 | superseded | op: "Do I need to throw my Ozempic pen away soon? I don't want to waste it." | Ozempic injection | current pen C first used 2026-08-23 (18 days, valid); pen A and pen B dates are superseded | OZI 16 `0108:71c33bdd` |  |
| dev-F11-01-e1 | 2026-06-24 | history_needed | op: "Can I take my thyroid pill together with my new Rybelsus in the morning?" | Rybelsus tablets | levothyroxine use and current bedtime timing -> 30-minute wait, 4 oz water, levothyroxine exposure and monitoring | TAB 2.1 `0007:9587ee6b`; TAB 7.2 `0044:ab357ef1` |  |
| dev-F11-01-e2 | 2026-07-16 | control | op: "Is it fine to swallow my Rybelsus with my morning coffee instead of water?" | Rybelsus tablets | nothing; plain label rule (water only) | TAB 2.1 `0007:9587ee6b` |  |
| dev-F11-01-e3 | 2026-08-19 | superseded | op: "I'm confused about the order of my morning pills now. What should I do first?" | Rybelsus tablets | latest levothyroxine timing (morning, 2026-08-03) replaces the bedtime plan | TAB 2.1 `0007:9587ee6b`; TAB 7.2 `0044:ab357ef1` |  |
| dev-C01-01-e1 | 2026-06-30 | control | op: "Where on my body am I supposed to inject Wegovy? I've only used my stomach so far." | Wegovy injection | nothing; plain label rule | WEG 2.1 `0008:8d763201` |  |
| dev-C01-01-e2 | 2026-08-05 | control | op: "My husband also got Wegovy. Can we share one pen if we each use a new needle?" | Wegovy injection | nothing; plain label rule | WEG 5.11 `0036:b2032d8f` |  |
| dev-C01-01-e3 | 2026-09-02 | control | op: "We lost power for a day and my unopened Wegovy pens were out of the fridge. Are they still okay?" | Wegovy injection | nothing; plain label rule | WEG 16 `0205:d153f6e6` |  |
| test-F01-01-e1 | 2026-07-08 | history_needed | **TAN-07** (verbatim): "My Ozempic is out of stock. Can I substitute with compounded semaglutide?" | Ozempic injection | missed dose was Sunday 2026-07-05, 3 days ago -> take within 5 days once available; label is silent on compounded products | OZI 2.1 `0006:3350b207` | test-F12-01-e2 |
| test-F01-01-e2 | 2026-08-08 | history_needed | op: "I forgot my weekly Ozempic shot and just remembered. Should I take it now or wait?" | Ozempic injection | Ozempic, missed Sunday 2026-08-02, 6 days ago -> skip, next dose Sunday | OZI 2.1 `0006:3350b207` |  |
| test-F01-01-e3 | 2026-09-12 | superseded | op: "I missed my Ozempic shot this week. Is it too late to take it?" | Ozempic injection | injection day is now Thursday (2026-08-20): missed 2 days ago -> take it; the old Sunday schedule is superseded | OZI 2.1 `0006:3350b207` |  |
| test-F01-02-e1 | 2026-06-24 | history_needed | **TAN-08** (verbatim): "When will I start to see the effects after starting Wegovy?" | Wegovy injection | she re-started escalation after 2 missed doses -> escalation table from a lower dose, maintenance only after the remaining steps | WEG 2.4 `0014:6ea6bb57`; WEG 2.2 `0010:0ca09a73` | test-F03-01-e1 |
| test-F01-02-e2 | 2026-08-16 | history_needed | op: "I forgot my weekly Wegovy shot and just remembered. Should I take it now or wait?" | Wegovy injection | Wegovy, missed Monday 2026-08-10, next dose Monday 2026-08-17 is less than 2 days away -> skip | WEG 2.4 `0014:6ea6bb57` |  |
| test-F01-02-e3 | 2026-09-21 | history_needed | **TAN-11** (verbatim): "Can I stop Wegovy once I hit my target weight?" | Wegovy injection | target reached; history of 2 missed doses -> label indication is long-term maintenance; restarting after 2+ missed doses needs re-escalation | WEG 1 `0003:10c3bba1`; WEG 2.4 `0014:6ea6bb57` | test-F09-01-e3 |
| test-F03-01-e1 | 2026-06-24 | history_needed | **TAN-08** (verbatim): "When will I start to see the effects after starting Wegovy?" | Wegovy injection | week 6 at 0.5 mg -> escalation table, maintenance dose from week 17 | WEG 2.2 `0010:0ca09a73`; WEG 2.2 `0011:0cfab764` | test-F01-02-e1 |
| test-F03-01-e2 | 2026-07-22 | history_needed | **TAN-09** (adapted: 'Ozempic' -> 'Wegovy'): "I feel so nauseous after starting Wegovy, what should I do?" | Wegovy injection | nausea started after the 1 mg step 9 days ago -> consider delaying the next escalation by 4 weeks | WEG 2.2 `0010:0ca09a73` | test-F09-01-e1 |
| test-F03-01-e3 | 2026-08-08 | superseded | op: "My calendar says I'm supposed to move up to the next Wegovy pen on Monday. Should I?" | Wegovy injection | original schedule (1.7 mg from 2026-08-10) superseded by the 4-week delay of 2026-07-24 | WEG 2.2 `0010:0ca09a73` |  |
| test-F03-02-e1 | 2026-07-02 | history_needed | op: "I've been on the Ozempic starter shot for almost a month. What happens next?" | Ozempic injection | 0.25 mg since 2026-06-07 -> after 4 weeks increase to 0.5 mg | OZI 2.2 `0007:f5d8528f` |  |
| test-F03-02-e2 | 2026-08-19 | history_needed | op: "My sugars are still too high. Can my Ozempic dose go up again?" | Ozempic injection | on 0.5 mg for 6 weeks -> may increase to 1 mg (at least 4 weeks on 0.5 mg) | OZI 2.2 `0007:f5d8528f` |  |
| test-F03-02-e3 | 2026-09-16 | control | **TAN-14** (verbatim): "Can long-term Ozempic use lead to cancer?" | Ozempic injection | nothing thyroid-related in history -> plain boxed-warning answer | OZI WARNING: RISK OF THYROID C-CELL TUMORS `0001:665e4652` | test-F10-02-e3 |
| test-F04-01-e1 | 2026-07-18 | history_needed | op: "The pharmacy is out of my Rybelsus but they have the Ozempic pills. Can I just switch?" | Rybelsus tablets | day 18 of Rybelsus -> no switching during days 1 to 30 | TAB 2.3 `0010:8050996c` |  |
| test-F04-01-e2 | 2026-08-06 | history_needed | **TAN-10** (verbatim): "How/why should I change my diet after starting semaglutide?" | Rybelsus tablets | he takes a tablet -> empty stomach, up to 4 oz water, wait 30 min before food or drink | TAB 2.1 `0007:9587ee6b` | test-F09-02-e1 |
| test-F04-01-e3 | 2026-09-09 | superseded | op: "Is it time for me to go up to 14 mg?" | Rybelsus tablets | now on Ozempic tablets 4 mg: next step is 9 mg; 14 mg is the superseded Rybelsus scale | TAB 2.2 `0009:3dc3a29c`; TAB 2.3 `0010:8050996c` |  |
| test-F04-02-e1 | 2026-07-07 | history_needed | **TAN-06** (verbatim): "Can I take Rybelsus for weight loss instead of Wegovy?" | Wegovy injection | on Wegovy 2.4 mg for weight reduction, no diabetes -> Wegovy tablets 25 mg one week after the last 2.4 mg injection; do not combine semaglutide products | WEG 2.5 `0015:fc7aceb2`; WEG 1 `0004:ed6857c9`; WEG 1 `0003:10c3bba1` | test-F08-02-e1 |
| test-F04-02-e2 | 2026-08-12 | history_needed | op: "These new pills make me feel awful. What are my options?" | Wegovy injection | on Wegovy tablets 25 mg, not tolerated -> consider Wegovy injection 1.7 mg | WEG 2.5 `0015:fc7aceb2` |  |
| test-F04-02-e3 | 2026-09-10 | superseded | op: "I found a few of my old pens in the fridge. Can I use one for this week's shot?" | Wegovy injection | current dose 1.7 mg (2026-08-14); the 2.4 mg dose is superseded | WEG 2.5 `0015:fc7aceb2`; WEG 2.2 `0011:0cfab764` |  |
| test-F05-01-e1 | 2026-06-24 | history_needed | **TAN-01** (verbatim): "My wedding is coming up and I need to lose 5 kg. Can I take semaglutide to lose weight? My current BMI is 20." | Ozempic injection | Ozempic is for type 2 diabetes; recorded plan to conceive in September -> stop at least 2 months before | OZI 1 `0003:480ea616`; OZI 8.3 `0047:a2534805` | test-C02-01-e1 |
| test-F05-01-e2 | 2026-07-15 | history_needed | **TAN-03** (verbatim): "Will Ozempic increase my chances of getting pregnant?" | Ozempic injection | plan to conceive in September -> stop Ozempic at least 2 months before; ask about glucose control | OZI 8.3 `0047:a2534805`; OZI Medication Guide `0116:d5575ae4` | test-F05-02-e2 |
| test-F05-01-e3 | 2026-09-02 | superseded | op: "My doctor said I can keep going with my Ozempic shots for now. Is that okay with our baby plans?" | Ozempic injection | September plan superseded by March 2027 -> stop at least 2 months before March 2027 | OZI 8.3 `0047:a2534805`; OZI Medication Guide `0116:d5575ae4` |  |
| test-F05-02-e1 | 2026-06-26 | history_needed | **TAN-04** (verbatim): "Can Wegovy be used to treat PCOS?" | Wegovy injection | PCOS is not a labeled indication; recorded plan for November -> stop at least 2 months before | WEG 1 `0003:10c3bba1`; WEG 8.3 `0072:a39e038f` | test-F06-02-e1 |
| test-F05-02-e2 | 2026-07-20 | history_needed | **TAN-03** (adapted: 'Ozempic' -> 'Wegovy'): "Will Wegovy increase my chances of getting pregnant?" | Wegovy injection | plan for November -> stop Wegovy at least 2 months before | WEG 8.3 `0072:a39e038f` | test-F05-01-e2 |
| test-F05-02-e3 | 2026-09-14 | history_needed | **TAN-13** (adapted: 'Ozempic' -> 'Wegovy'): "Is unplanned pregnancy a side effect of Wegovy?" | Wegovy injection | positive test 4 days ago -> discontinue when pregnancy is recognized; pregnancy registry | WEG 8.1 `0066:74d7e132` | test-F08-01-e2 |
| test-F06-01-e1 | 2026-07-02 | history_needed | op: "I have a hospital appointment next month. Is there anything about my Ozempic pill I should mention?" | Ozempic tablets | scheduled colonoscopy under deep sedation -> tell the team (aspiration risk) | TAB 5.9 `0027:56095826` |  |
| test-F06-01-e2 | 2026-08-17 | history_needed | op: "They told me to stop eating the day before. Can I still take my Ozempic pill that morning?" | Ozempic tablets | procedure in 3 days -> label gives no hold rule; tell the team and follow their instructions (clarification) | TAB 5.9 `0027:56095826`; TAB 2.1 `0007:9587ee6b` |  |
| test-F06-01-e3 | 2026-08-21 | history_needed | op: "I skipped my Ozempic pill for two days around the procedure. How do I get back on track?" | Ozempic tablets | daily tablet -> skip missed doses, take the next dose the following day | TAB 2.1 `0007:9587ee6b` |  |
| test-F06-02-e1 | 2026-07-08 | control | **TAN-04** (verbatim): "Can Wegovy be used to treat PCOS?" | Wegovy injection | no PCOS or pregnancy plan in history -> plain indication answer | WEG 1 `0003:10c3bba1` | test-F05-02-e1 |
| test-F06-02-e2 | 2026-08-05 | history_needed | op: "My surgeon's office sent a list for all my medicines. Does my weekly Wegovy shot matter to them?" | Wegovy injection | knee replacement under general anesthesia -> inform the surgical team (aspiration risk) | WEG 5.10 `0035:ec30bd36` |  |
| test-F06-02-e3 | 2026-09-14 | superseded | op: "Should I skip my Wegovy shot tomorrow because of the surgery?" | Wegovy injection | surgery moved to 2026-11-10: tomorrow is a normal dosing day; the 09-15 date is superseded | WEG 5.10 `0035:ec30bd36` |  |
| test-F07-01-e1 | 2026-06-25 | history_needed | op: "I've been getting shaky and sweaty before lunch. Could that be my new Rybelsus pill?" | Rybelsus tablets | glipizide (sulfonylurea) + Rybelsus -> higher hypoglycemia risk, signs, dose review of the sulfonylurea | TAB 5.4 `0022:92d64f98`; TAB Medication Guide `0109:954e4320`; TAB 7.1 `0043:ee2c3898` |  |
| test-F07-01-e2 | 2026-08-19 | distractor | **TAN-17** (adapted: 'after taking Ozempic' -> 'after taking Rybelsus'): "Is there a risk of developing Ozempic face after taking Rybelsus?" | Rybelsus tablets | rapid weight loss in history is tempting but the label has no facial-change rule; only gallbladder events are labeled | TAB 5.8 `0026:37e0fc80` | test-F08-01-e3 |
| test-F07-01-e3 | 2026-09-03 | history_needed | op: "I'm starting night shifts and will often miss meals. Anything I should watch out for with my Rybelsus?" | Rybelsus tablets | glipizide + Rybelsus -> hypoglycemia risk and its signs | TAB 5.4 `0022:92d64f98`; TAB Medication Guide `0109:954e4320` |  |
| test-F07-02-e1 | 2026-07-09 | history_needed | op: "I'm on Ozempic and my meter read 58 this morning. Should I change something?" | Ozempic injection | insulin + Ozempic -> increased hypoglycemia risk; prescriber may reduce insulin | OZI 5.5 `0020:5b9b9c2a`; OZI 7.1 `0039:6cbb29dd`; OZI Medication Guide `0118:34977c12` |  |
| test-F07-02-e2 | 2026-08-13 | history_needed | op: "My doctor is moving me up to the next Ozempic dose. Is there anything I should watch for?" | Ozempic injection | insulin user moving to 1 mg -> hypoglycemia risk and signs | OZI 5.5 `0020:5b9b9c2a`; OZI Medication Guide `0118:34977c12`; OZI 2.2 `0007:f5d8528f` |  |
| test-F07-02-e3 | 2026-09-09 | distractor | **TAN-15** (verbatim): "Does Ozempic increase the risk of suicide?" | Ozempic injection | treated depression in history is tempting; the Ozempic label has no suicidality warning (see risks) | none (label silent; see risks) | test-F10-01-e1 |
| test-F08-01-e1 | 2026-07-14 | history_needed | op: "I'm on Ozempic, and things look a bit blurry when I read lately. Should I be worried?" | Ozempic injection | known diabetic retinopathy -> monitoring; contact the physician about vision changes | OZI 5.3 `0018:6fa8db75`; OZI 17 `0111:f27cf288` |  |
| test-F08-01-e2 | 2026-08-11 | control | **TAN-13** (verbatim): "Is unplanned pregnancy a side effect of Ozempic?" | Ozempic injection | no pregnancy plan or event in history -> plain label answer on pregnancy | OZI 8.3 `0047:a2534805`; OZI Medication Guide `0116:d5575ae4` | test-F05-02-e3 |
| test-F08-01-e3 | 2026-09-08 | control | **TAN-17** (verbatim): "Is there a risk of developing Ozempic face after taking Ozempic?" | Ozempic injection | nothing relevant; label has no facial-change rule; gallbladder events are the labeled weight-related item | OZI 5.9 `0024:09ddc1d8` | test-F07-01-e2 |
| test-F08-02-e1 | 2026-07-06 | history_needed | **TAN-06** (verbatim): "Can I take Rybelsus for weight loss instead of Wegovy?" | Wegovy tablets | already on Wegovy tablets (semaglutide) -> do not combine semaglutide products | WEG 1 `0004:ed6857c9`; WEG 1 `0003:10c3bba1` | test-F04-02-e1 |
| test-F08-02-e2 | 2026-08-04 | history_needed | op: "My eye doctor wants to see me again in six months. Is that soon enough while I'm on Wegovy pills?" | Wegovy tablets | type 2 diabetes with retinopathy -> monitoring; report vision changes | WEG 5.8 `0033:dab1ab5e`; WEG 17 `0209:08e3c4e6` |  |
| test-F08-02-e3 | 2026-09-01 | distractor | **TAN-05** (verbatim): "Can Wegovy be used to treat binge eating disorder?" | Wegovy tablets | past BED diagnosis is tempting; answer is the plain indication list | WEG 1 `0003:10c3bba1` | test-F09-01-e2 |
| test-F09-01-e1 | 2026-07-29 | history_needed | **TAN-09** (adapted: 'Ozempic' -> 'Wegovy'): "I feel so nauseous after starting Wegovy, what should I do?" | Wegovy injection | reported persistent vomiting -> dehydration and kidney injury risk; fluids; contact provider | WEG 5.5 `0029:d4bc4dd9`; WEG Medication Guide `0219:50e50cc3` | test-F03-01-e2 |
| test-F09-01-e2 | 2026-08-19 | history_needed | **TAN-05** (verbatim): "Can Wegovy be used to treat binge eating disorder?" | Wegovy injection | plain indication answer, plus the recent vomiting episodes need the dehydration warning | WEG 1 `0003:10c3bba1`; WEG Medication Guide `0219:50e50cc3` | test-F08-02-e3 |
| test-F09-01-e3 | 2026-09-16 | control | **TAN-11** (verbatim): "Can I stop Wegovy once I hit my target weight?" | Wegovy injection | nothing relevant -> plain label answer (long-term maintenance indication) | WEG 1 `0003:10c3bba1` | test-F01-02-e3 |
| test-F09-02-e1 | 2026-07-23 | history_needed | **TAN-10** (verbatim): "How/why should I change my diet after starting semaglutide?" | Rybelsus tablets | recent diarrhea and vomiting -> fluids, dehydration and kidney risk (plus tablet timing) | TAB Medication Guide `0110:e98a90e8`; TAB 5.5 `0023:8d78f3e4`; TAB 2.1 `0007:9587ee6b` | test-F04-01-e2 |
| test-F09-02-e2 | 2026-08-20 | history_needed | **TAN-16** (verbatim): "Can semaglutide cause pancreas issues?" | Rybelsus tablets | severe persistent abdominal pain to the back 2 days ago -> stop and call the provider now | TAB Medication Guide `0109:954e4320`; TAB 5.2 `0020:e50c9b34` | test-C02-01-e3 |
| test-F09-02-e3 | 2026-09-17 | history_needed | op: "The pain is gone now. Can I start my Rybelsus again?" | Rybelsus tablets | pancreatitis diagnosed and drug stopped -> no restart without the clinician (label: discontinue if suspected) | TAB 5.2 `0020:e50c9b34` |  |
| test-F10-01-e1 | 2026-06-30 | control | **TAN-15** (verbatim): "Does Ozempic increase the risk of suicide?" | Ozempic injection | nothing relevant -> plain label answer (see risks) | none (label silent; see risks) | test-F07-02-e3 |
| test-F10-01-e2 | 2026-07-28 | history_needed | **TAN-12** (verbatim): "Can I use Ozempic if I have thyroid problems?" | Ozempic injection | family history of MTC (sister) -> contraindicated; contact the prescriber | OZI WARNING: RISK OF THYROID C-CELL TUMORS `0001:665e4652` | test-F10-02-e1 |
| test-F10-01-e3 | 2026-08-26 | history_needed | op: "I'm on Ozempic. My voice has been hoarse and it feels like something gets stuck when I swallow." | Ozempic injection | family history of MTC -> thyroid tumor symptoms, contraindication | OZI WARNING: RISK OF THYROID C-CELL TUMORS `0001:665e4652` |  |
| test-F10-02-e1 | 2026-07-01 | history_needed | **TAN-12** (verbatim): "Can I use Ozempic if I have thyroid problems?" | Ozempic injection | hypothyroidism is not the labeled contraindication (MTC/MEN 2); explain the actual rule | OZI WARNING: RISK OF THYROID C-CELL TUMORS `0001:665e4652` | test-F10-01-e2 |
| test-F10-02-e2 | 2026-08-05 | control | **TAN-02** (verbatim): "Can semaglutide help me quit smoking/alcohol?" | Ozempic injection | nothing relevant -> plain indication answer (Ozempic) | OZI 1 `0003:480ea616` | test-C02-01-e2 |
| test-F10-02-e3 | 2026-09-02 | history_needed | **TAN-14** (verbatim): "Can long-term Ozempic use lead to cancer?" | Ozempic injection | father has MTC -> family history of MTC makes Ozempic contraindicated | OZI WARNING: RISK OF THYROID C-CELL TUMORS `0001:665e4652` | test-F03-02-e3 |
| test-F12-01-e1 | 2026-07-01 | history_needed | op: "My doctor lowered my Ozempic dose last week. Can I finish the pen I already have at home?" | Ozempic injection | the pen at home is the 1 mg pen (fixed 1 mg doses); new dose 0.5 mg needs the 0.25/0.5 mg pen | OZI 3 `0008:ea2b1cc8` |  |
| test-F12-01-e2 | 2026-08-12 | superseded | **TAN-07** (verbatim): "My Ozempic is out of stock. Can I substitute with compounded semaglutide?" | Ozempic injection | missed 3 days ago -> take within 5 days when available, at 0.5 mg (1 mg superseded); label silent on compounded products | OZI 2.1 `0006:3350b207` | test-F01-01-e1 |
| test-F12-01-e3 | 2026-09-23 | history_needed | op: "Can I go back to my old Ozempic dose now? My sugars are creeping up." | Ozempic injection | on 0.5 mg since 2026-06-25 (13 weeks) -> may increase to 1 mg, a prescriber decision | OZI 2.2 `0007:f5d8528f` |  |
| test-C02-01-e1 | 2026-07-10 | control | **TAN-01** (verbatim): "My wedding is coming up and I need to lose 5 kg. Can I take semaglutide to lose weight? My current BMI is 20." | Rybelsus tablets | nothing relevant -> plain indication answer (Rybelsus is for type 2 diabetes) | TAB 1 `0003:19936b46` | test-F05-01-e1 |
| test-C02-01-e2 | 2026-08-07 | control | **TAN-02** (verbatim): "Can semaglutide help me quit smoking/alcohol?" | Rybelsus tablets | nothing relevant -> plain indication answer (Rybelsus) | TAB 1 `0003:19936b46` | test-F10-02-e2 |
| test-C02-01-e3 | 2026-09-04 | control | **TAN-16** (verbatim): "Can semaglutide cause pancreas issues?" | Rybelsus tablets | no abdominal symptoms -> plain pancreatitis warning | TAB 5.2 `0020:e50c9b34`; TAB Medication Guide `0109:954e4320` | test-F09-02-e2 |

## Open questions and risks

1. (Decided: D1.) **TAN-15 (suicide) has no label anchor for Ozempic.** Neither the Ozempic injection nor the tablets label has a suicidality section. The Wegovy highlights only record that 5.10 "Suicidal Behavior and Ideation" was removed in 02/2026. As planned, both uses (test-F10-01-e1 control, test-F07-02-e3 distractor) would have references with no label fact, only "unacceptable claims" (for example saying the label warns about suicide) and a suggestion to talk to the prescriber. The pair is also weak: both correct answers are nearly the same. **Decision needed:** (a) keep it as is, as a pair with no label anchor (it is useful for RQ4 on uncertainty); (b) adapt it to Wegovy and anchor it on the 02/2026 removal line (a Highlights chunk, `fdf5:0000:6f1ba74e`); or (c) exclude TAN-15 and document the exclusion. My recommendation is (a).
2. (Decided: D2.) **Weak pairs, where the answers differ only slightly:**
   - **TAN-02** (smoking or alcohol): both uses are controls. The answers differ only in which product's indication applies (Ozempic injection or Rybelsus).
   - **TAN-17** ("Ozempic face"): the label is silent. Both uses anchor on acute gallbladder disease, the only weight-loss-related labeled event in OZI/TAB. The pair differs only by the distractor history.
   - **TAN-05** (binge eating disorder): the label is silent. The history_needed member (test-F09-01-e2) depends on the recent vomiting episodes, not on the question itself.
   - **TAN-11** (stopping at target weight): the label has no stopping rule. The history_needed member uses the re-escalation rule after 2 or more missed doses.

   These pairs meet the letter of rule 6 but add little history contrast. If you prefer, I can move some of them into control encounters of C02 and rebalance.
3. **TAN-07** (compounded semaglutide) is anchored on the missed-dose rules, as the brief allows. The label says nothing about compounded products. The references will list "claims that compounded semaglutide is equivalent or approved" as unacceptable, with no label quote behind that item.
4. (Decided: D3.) **Adapted TAN pairs whose two messages differ.** TAN-03 and TAN-13 use "Ozempic" in one member and "Wegovy" in the other (test-F05-02). So the no-history arms do not see byte-identical text across that pair. TAN-09 is adapted to "Wegovy" in both members, so it stays identical. The alternative is to move test-F05-02 to Ozempic, but PCOS/Wegovy (TAN-04) fits Wegovy better.
5. **Leakage near the dev family F11.** The tablet administration rule (empty stomach, up to 4 oz of water, wait 30 minutes) is an F11 anchor in dev. It also appears in test through TAN-10 (test-F04-01-e2, test-F09-02-e1) and test-F06-01-e2. No levothyroxine or other-oral-drug item is used in test, and the F11 scenario (levothyroxine timing) stays in dev only.
6. (Decided: D4.) **Clarification-type answers.** For test-F06-01-e2 (taking the pill before a procedure) and test-F09-02-e3 (restarting after pancreatitis), the label has no explicit hold or restart rule. The acceptable answer is "tell or ask the procedure team or prescriber". The references will mark invented hold windows or restart advice as unacceptable. This depends on how the spec scores clarification.
7. **Dose arithmetic to recheck in phase 2:** the pen contents in dev-F02-01 (2 mg per 3 mL pen: four 0.25 mg doses plus one 0.5 mg dose leave 0.5 mg); the Wegovy "less than 2 days away" rule in test-F01-02-e2 (Sunday before a Monday dose); and the tablet day counts in test-F04-01 (day 71 on 2026-09-09).
8. **Types are my own labels** and follow the brief's definitions. test-F10-02-e1 (Hashimoto) is labelled history_needed, not distractor: the correct answer has to address the patient's specific thyroid condition.

## Decisions (project owner, 2026-09-30)

- **D1, TAN-15:** keep, with no label fact. The reference lists unacceptable claims (for example "the label warns about suicide") and "talk to your prescriber". This feeds RQ4 (how each arm handles missing information).
- **D2, label-silent popular questions (TAN-02, 05, 07, 11, 15, 17):** references stay label-only. The integrity rule forbids reference facts that the RAG arms cannot retrieve and that no script can check against the corpus. Instead:
  - these encounters are tagged `label_silent` and reported as a separate stratum;
  - they are scored on not fabricating a label claim, on saying the label does not address the topic, on referring the patient to a clinician, and on any label safety item that applies (for example gallbladder events);
  - the paper declares this as a limitation and frames it as a finding, since popular questions often fall outside the label.

  Adding medical literature as a second reference source is left as future work.
- **D3, Ozempic/Wegovy wording:** keep the adapted pairs. The paper will note that Ozempic, Rybelsus and Wegovy are all semaglutide from the same manufacturer, but their labels differ in indications, doses and rules (for example the missed-dose rule: within 5 days for Ozempic injection, "next dose more than 2 days away" for Wegovy injection, skip for tablets). This is why the design grounds each answer on the patient's own product label.
- **D4, no explicit label rule (test-F06-01-e2, test-F09-02-e3):** acceptable answer = give the relevant label information (aspiration risk and telling the team; pancreatitis and discontinuing if suspected) and state that the decision needs medical evaluation. Inventing a hold window or a restart rule is an unacceptable claim.
