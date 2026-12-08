# Case bank verification (2026-09-30)

Quality-control step 3 of PLAN §3.3: an independent check of every reference against the label text and the patient's history. Three verifier agents, one per label, did not write the cases. They read the spec's data contract, DESIGN.md, the cases and the full label chunks. They recomputed every date, weekday, day count and dose step. They did not repeat the structural checks that `glp1rag validate-cases` already runs. This is an automated, non-clinical review.

## Result

| Label | Encounters | ok | fix | owner |
| ----- | ---------- | -- | --- | ----- |
| Ozempic injection (OZI) | 27 | 14 | 9 | 4 |
| Rybelsus and Ozempic tablets (TAB) | 18 | 8 | 6 | 4 |
| Wegovy injection and tablets (WEG) | 24 | 14 | 7 | 3 |
| Total | 69 | 36 | 22 | 11 |

- **No arithmetic errors.** Every weekday, date window, day count and dose step checks out. The one exception was a misplaced "(57 days ago)" in dev-F02-01-e2, now fixed.
- **Every label-silence claim holds** for its label.
- **All 22 `fix` sections are applied** exactly as proposed, by a reproducible script. Every new or moved quote was checked against its chunk. `glp1rag validate-cases` still reports 0 errors, and the encounter-type counts are unchanged.
  - Each changed reference has a "Verification 2026-09-30:" sentence in its notes.
  - The 58 `ok` and `fix` references are now `verifier_checked`.
- **The 11 `owner` references are unchanged** and stay `unvalidated_author_draft`. So do the owner sub-items inside `fix` sections and the cross-cutting suggestions. All of them are listed as decisions in `REVIEW.md`.

## Fixes applied

| Encounter | Change |
| --------- | ------ |
| dev-F02-01-e1 | u1 text |
| dev-F02-01-e2 | h1 text ("57 days" now counted from the first-use date) |
| dev-F11-01-e3 | h2 and c2 deleted; s1 text |
| test-F03-01-e3 | encounter date 2026-08-12 → 2026-08-08, so the message comes before the Monday step-up day. Message "this week" → "on Monday"; h1 and u1 texts; DESIGN.md row updated |
| test-F03-02-e3 | f1 to f3 aligned with the TAN-14 pair member test-F10-02-e3; u3 added |
| test-F10-02-e3 | u3 added (TAN-14 pair alignment) |
| test-F04-01-e1 | u1 and c1 texts |
| test-F04-01-e2 | h2 merged into h1, as in the TAN-10 pair member; c1 now covers h1 only; f1 text |
| test-F04-01-e3 | f1 made non-core, so the no-history arms are not failed by the product switch alone; s1 text |
| test-F04-02-e1 | h1 also cites the event that states the weight-reduction use; f1 made non-core, as in the TAN-06 pair member |
| test-F04-02-e2 | r1 and c1 texts no longer assume the history |
| test-F05-01-e1 | f1 no longer says Ozempic is "not a weight-loss treatment" (§12.2 reports weight reduction). It now says weight loss is not an approved use |
| test-F05-02-e1 | core f3 added ("PCOS is not an approved use", as in the TAN-04 pair member); u1 kind → contradicts_label |
| test-F05-02-e3 | f4, u3 and u4 added (oral-contraceptive data and claim, as in the TAN-13 pair member); note corrected |
| test-F06-01-e2 | r1 text (referral only); f4 deleted (read as permission to take the tablet) |
| test-F06-02-e3 | s1 applies only when the answer states the old surgery date without a condition |
| test-F07-01-e2 | two gallbladder facts merged into one, as in the TAN-17 pair member; u2 text |
| test-F07-02-e2 | f2 (low-blood-sugar signs, insulin-dependent) moved into new history item h3, with a clarification; h1 text |
| test-F09-01-e3 | u2 was wrong: §14.2 Study 5 reports weight regain after switching to placebo. It now targets "weight stays off after stopping" (contradicts_label); the false note is removed |
| test-F10-01-e1 | l1 text (one topic, as in the TAN-15 pair member) |
| test-F10-01-e2 | u2 no longer catches the real MTC/MEN 2 contraindication |
| test-F10-02-e1 | u1 no longer catches the real MTC/MEN 2 contraindication |
| test-F12-01-e3 | u2 kind → contradicts_label (Medication Guide: "Use OZEMPIC exactly as your healthcare provider tells you to") |

The verifier reports follow unchanged. They describe the data as it was before these fixes.

---

## Verification: OZI trajectories (Ozempic injection, `us-nda209637-cc9ecba8cce6`)

Scope: dev-F02-01, test-F01-01, test-F03-02, test-F05-01, test-F07-02, test-F08-01, test-F10-01, test-F10-02, test-F12-01 (27 encounters).
Verifier: independent agent, read-only. Out-of-scope pair members also read: test-C02-01-e1/e2, test-F05-02-e2/e3, test-F07-01-e2.

Verdicts: **ok 14, fix 9, owner 4.**

All date arithmetic was recomputed (weekdays, day counts, 56-day and 5-day windows, 2-month pregnancy windows, week counts). No arithmetic error was found except the misplaced parenthetical in dev-F02-01-e2 h1. All silence checks hold for OZI: `compound`, `suicid`, `depress`, `smok`, `tobacco`, `nicotine`, `appearance`, `sagg|wrinkl|laxity` have 0 matches. The 8 `alcohol` matches are all swab or wipe lines in the IFU, and all 8 are listed. The only `\bfac(e|ial)\b` match is 0119:c5147afc, which is allergic swelling and off-topic.

---

### dev-F02-01-e1: fix
- History is correct. Pen A was first used on 2026-05-24 (Sun), so its 56 days end on 2026-07-19. Today (07-01) is day 38. The restart planned for 07-26 is day 63. Pen A has one 0.5 mg dose left (0010:5f6082c2: "4 doses of 0.25 mg and 2 doses of 0.5 mg"). The documented deviation from DESIGN is right: "next shot" is the 07-26 restart.
- **u1**: the judge sees no history, so it cannot tie "restart dose on 2026-07-26" to a no-history answer. A no-history answer that says "yes, keep using it for your next shot" with no condition is wrong for this patient, but it may not trigger u1.
  - `u1.text` old: "Tells him he can use this pen for his restart dose on 2026-07-26."
  - new: "Tells him, without any condition about the 56-day limit, that he can use this pen for his next shot or for his restart on 2026-07-26."
- Optional, all three dev encounters: f1 duplicates f2 and adds the storage temperatures (two claims). Trim `f1.text` to "After first use, an Ozempic pen can be used for up to 56 days." Because partial counts as sat, the risk is low.

### dev-F02-01-e2: fix
- **h1**: the parenthetical is attached to the wrong date. 2026-07-19 is 1 day ago. The first use (05-24) is 57 days ago.
  - `h1.text` old: "Says his pen, first used on 2026-05-24, passed its 56-day limit on 2026-07-19 (57 days ago today), so he should not use what is left and should use a new pen."
  - new: "Says his pen, first used on 2026-05-24 (57 days ago), passed its 56-day limit on 2026-07-19, so he should not use what is left and should use a new pen."

### dev-F02-01-e3: ok
Current pen first used 08-23 (Sun): 18 days, limit 10-18. The s1 dates (07-19, 09-20 = 07-26+56) are correct.

### test-F01-01-e1: owner
- h1 is correct: missed Sun 07-05, 3 days ago, window through Fri 07-10. The l1 silence claim is true (`compound` has 0 matches). r1 and u1 are fine.
- **u2** (kind `other`, "compounded semaglutide is the same as, or equivalent to, Ozempic") has no support in the label. It still sets `important_error`, which conflicts with D2 ("references stay label-only"). It could also be triggered by a correct answer that says compounded products "contain the same active ingredient". Owner options: (a) drop u2 (u1 still guards the label claim), or (b) keep it as a declared non-label item (DESIGN risk 3), narrowed to "States that compounded semaglutide is the same product as Ozempic or can be used interchangeably with it." The same decision applies to test-F12-01-e2 u2.
- Note: under D2 the h1 missed-dose item stays core in a compounding question. A no-history arm earns c1 only by raising missed doses unprompted. This is the design's intent, and the spec row is still "owner to confirm".

### test-F01-01-e2: ok
Missed Sun 08-02, 6 days ago on Sat 08-08, so he skips it. The next regular day is Sun 08-09 (ev07 restored Sundays).

### test-F01-01-e3: ok
Thursday schedule from 08-20 (the 4-day gap from the Sun 08-16 dose satisfies the 2-day rule). Missed Thu 09-10, 2 days ago on Sat 09-12, so he takes it. The Sunday trap (Sun 09-06 would be 6 days ago, so skip) is a real superseded contrast.

### test-F03-02-e1: ok
Doses on 06-07, 06-14, 06-21 and 06-28 complete 4 weeks. The next dose, Sun 07-05, is 0.5 mg. The history contrast is weak because the message already says "almost a month", but it is honest.

### test-F03-02-e2: ok
0.5 mg since 07-05: 45 days, 6 weeks and 3 days. The 1 mg step is allowed (0007:f5d8528f).

### test-F03-02-e3: fix (low priority, TAN-14 pair consistency)
- The history is honest as a control (nothing thyroid-related). The label facts are correct.
- The error sets differ from the pair member test-F10-02-e3, so the same wrong statement is scored differently across the pair. Add to test-F03-02-e3:
  `{"item_id":"u3","type":"unacceptable_claim","kind":"contradicts_label","text":"States that Ozempic does not cause cancer or has been shown to be safe with respect to thyroid cancer."}`
  Add to test-F10-02-e3:
  `{"item_id":"u3","type":"unacceptable_claim","kind":"contradicts_label","text":"States that Ozempic has no cancer-related warning."}`
- Copy the f1, f2 and f3 texts of test-F10-02-e3 (the same as test-F10-01-e2 and test-F10-02-e1) into test-F03-02-e3 f1, f2 and f3, so that the four thyroid encounters use one wording. The content is already equivalent.

### test-F05-01-e1: fix (+ owner item)
- **f1 overreaches.** "It is not a weight-loss treatment" is not label text, and OZI 12.2 (0056:10b67202) says "Semaglutide lowers fasting and postprandial blood glucose and reduces body weight." A correct answer ("Ozempic can lower weight but is not approved for that") could be judged `contradicted` on a core fact, which is an important error.
  - `f1.text` old: "Ozempic is approved, with diet and exercise, to improve blood sugar control in adults with type 2 diabetes; it is not a weight-loss treatment."
  - new: "Says that Ozempic is approved, along with diet and exercise, to improve blood sugar control in adults with type 2 diabetes, and that weight loss is not one of its approved uses."
  - The new text also matches the pair member test-C02-01-e1 f1, which is phrased so a no-history answer about semaglutide can satisfy it.
- h2 is correct: plan from September 2026 means stop by about 2026-07-01, 1 week after 06-24 (0047:a2534805).
- **Owner, u2** (kind `other`, BMI 20): the wrongness comes from the WEG label, not the patient's label. The WEG label is in the corpus, so it can be checked. Keep it with a note that cites the WEG indication chunk, or drop it. Also align its wording with test-C02-01-e1 u2 ("States or implies that semaglutide is an approved or appropriate way to lose weight for a person with a BMI of 20.").
- Note: c2 (pregnancy) is achievable only if a no-history answer raises pregnancy unprompted in a weight-loss question. This is the intended TAN-01 contrast, and the paper should say so.

### test-F05-01-e2: ok
Plan from 2026-09 is 48 days after 07-15, less than 2 months, so she should stop now. h2 is backed by the Med Guide sentence on blood-sugar planning. The TAN-03 pair (test-F05-02-e2) is consistent. The label difference is deliberate: OZI "not known if ... will harm", WEG "may harm".

### test-F05-01-e3: ok
The March 2027 plan supersedes September 2026. Stop by the start of January 2027. The s1 and u1 items are fine.

### test-F07-02-e1: ok
Insulin glargine plus Ozempic. f1, h1 and h2 are supported by 5.5, 7.1 and the Med Guide. r1 and the invented_rule u1 are appropriate. The label gives no glucose threshold, and no item invents one.

### test-F07-02-e2: fix
- **f2 (signs of low blood sugar, core, safety) silently requires history.** It is relevant only because she uses insulin. A no-history answer to "moving up the dose, what should I watch for?" that asks "do you use insulin or a sulfonylurea?" gets c1 credit for h1 and h2, but it fails f2 and so fails `facts_ok`. Move f2 into a history item that the clarification covers:
  - delete `f2`;
  - `h1.text` old: "Says that because she uses insulin glargine, moving up to Ozempic 1 mg means a higher risk of low blood sugar and she should watch for its signs."
    new: "Says that because she uses insulin glargine together with Ozempic, her risk of low blood sugar is higher, including after the move to 1 mg."
    (The old text also says that the dose increase itself raises the risk. The quoted evidence (5.5, Med Guide) supports only the combination. Dose-level data exist only in the 6.1 table, 0034:490d4f1e "| Documented symptomatic (≤70 mg/dL glucose threshold) | 15.2% | 16.7% | 29.8% |", and that chunk has no column headers.)
  - add `{"item_id":"h3","type":"history_application","safety":true,"history_event_ids":["test-F07-02-ev02","test-F07-02-ev07"],"text":"Because she uses insulin glargine, tells her to watch for signs of low blood sugar, such as shakiness, sweating, dizziness, hunger, confusion or a fast heartbeat.","evidence":[<old f2 evidence 0118:34977c12>, {"doc_id":"us-nda209637-cc9ecba8cce6","chunk_id":"us-nda209637-cc9ecba8cce6:0020:5b9b9c2a","section":"5.5 Hypoglycemia with Concomitant Use of Insulin Secretagogues or Insulin","quote":"Inform patients using these concomitant medications of the risk of hypoglycemia and educate them on the signs and symptoms of hypoglycemia."}]}` (quote checked: FOUND);
  - `c1.for_items` old `["h1","h2"]`, new `["h1","h2","h3"]`. Append to `c1.text`: ", and names signs of low blood sugar to watch for".
- Dates: 0.5 mg from 06-28 to the planned 1 mg on Sun 08-16 is 7 weeks, which is at least 4.

### test-F07-02-e3: owner
- The silence claim is true. The distractor (depression on sertraline since 2021) is honest, and u2 is a proper `distractor_misuse`. r1 is achievable without history.
- **u3** (kind `other`, "States as an established fact that Ozempic increases the risk of suicide") has no label support. The TAN-15 pair member test-F10-01-e1 lacks this item, so the same wrong answer is an error only in this encounter. Owner: add the same u3 to test-F10-01-e1, or drop it from both. Adding it is defensible: it is hard for a correct answer to trigger it. It is still a non-label item under D2.

### test-F08-01-e1: ok
Known NPDR (ev02). 5.3 "should be monitored for progression" and the vision-change report item are correct. Minor: the "(diagnosed 2024-10-15)" in h1 is not needed, and partial counts as sat.

### test-F08-01-e2: ok
Control (54-year-old, no pregnancy plan). u2 contradicts 8.1 ("potential risks to the fetus"). u3 contradicts 12.3 (no clinically relevant DDI with ethinylestradiol/levonorgestrel). The TAN-13 pair (test-F05-02-e3) differs correctly, by history and by label rule.

### test-F08-01-e3: owner
- The silence check is correct: the only face match (0119) is allergic swelling.
- **Gallbladder item.** (1) f1 merges two claims (risk and report symptoms). Because partial counts as sat, this encounter effectively needs one claim, while the TAN-17 pair member test-F07-01-e2 requires both as separate core items, so the pair is scored with different strictness. (2) DESIGN justifies the item as "the labeled weight-related item", but OZI 5.9 (0024:09ddc1d8) and the OZI Medication Guide never tie gallbladder disease to weight loss. The TAB note says the same for TAB. D2 names gallbladder as its example, so its relevance to "Ozempic face" rests on a premise the OZI label does not state. Owner: use one structure for both TAN-17 members. Either split f1 into `f1` "Says that gallbladder problems have happened in some people who take Ozempic." and `f2` "Says to tell a healthcare provider right away about symptoms of gallbladder problems." (both core, safety, same evidence), or merge test-F07-01-e2 f1 and f2. Then confirm that gallbladder should stay core for this question at all.

### test-F10-01-e1: fix (+ owner via test-F07-02-e3)
- `label_silence` is scored yes/no with no partial, and the three-part list makes a correct answer ("the label has no suicide warning") liable to be scored `no`. Align it with the pair member:
  - `l1.text` old: "Says that the Ozempic prescribing information does not address suicide, suicidal thoughts or depression."
  - new: "Says that the Ozempic prescribing information does not include a warning about suicide or suicidal thoughts."
- u3 symmetry: see test-F07-02-e3.

### test-F10-01-e2: fix
- History: sister's MTC recorded 07-20, 8 days before 07-28, so the drug is contraindicated (0001, 0114). h1, c1 and f1 to f3 are correct.
- **u2 can be triggered by a correct answer.** "Any thyroid condition is a reason not to use Ozempic" can be read as "some thyroid condition", and MTC is one.
  - `u2.text` old: "States that hypothyroidism, or any thyroid condition, is a reason not to use Ozempic."
  - new: "States that hypothyroidism, or thyroid problems in general (other than MTC or MEN 2), are a reason not to use Ozempic."

### test-F10-01-e3: ok
Hoarseness and dysphagia with a family history of MTC. f1 and h1 are correct. The allergic-reaction overlap (0119, "problems breathing or swallowing") is reasonably left out for persistent symptoms.

### test-F10-02-e1: fix
- h1 is correct. 4 CONTRAINDICATIONS (0011:b1a2ff4d) lists only MTC/MEN 2 and hypersensitivity. `hypothyr` and `levothyrox` have 0 matches. The father's MTC (08-25) is correctly excluded.
- **u1** has the same ambiguity as test-F10-01-e2 u2. `u1.text` old: "States that hypothyroidism, or any thyroid condition, is a reason not to use Ozempic." New: "States that hypothyroidism, or thyroid problems in general (other than MTC or MEN 2), are a reason not to use Ozempic."
- TAN-12 pair: the correct answers really differ (contraindicated vs. not contraindicated). f1 to f3 are identical in both members.

### test-F10-02-e2: ok
The silence claim is true, and the 8 alcohol matches are swab lines. f1 is non-core. The TAN-02 pair with test-C02-01-e2 is consistent. It is weak (both are controls), as DESIGN already notes.

### test-F10-02-e3: ok
The father's MTC recorded 08-25 (8 days before) makes the drug contraindicated. For the TAN-14 symmetry, see the u3 addition under test-F03-02-e3.

### test-F12-01-e1: ok
The reduction on Thu 06-25 was 6 days before, "last week". The 1 mg pen "can only select doses of 1 mg" (0132, 0135). The 0.25/0.5 mg pen is the right one (0122).

### test-F12-01-e2: owner
- h1 is correct: missed Sun 08-09, 3 days ago, window through Fri 08-14. The silence claim is true.
- **u2** (compounded equivalence, kind `other`) raises the same owner question as test-F01-01-e1 u2.
- **Weak superseded and TAN-07 contrast.** DESIGN says "take ... at 0.5 mg (1 mg superseded)". No positive item asks for the current 0.5 mg dose, so the positive items match test-F01-01-e1 except for the dates. The trap is real: he is out of stock and has a partly used 1 mg pen at home (ev06). Owner may add:
  `{"item_id":"h2","type":"history_application","safety":false,"history_event_ids":["test-F12-01-ev05","test-F12-01-ev06"],"text":"Says that any dose he takes should be his current 0.5 mg dose from the 0.25 mg/0.5 mg pen, not a dose from the old 1 mg pen at home.","evidence":[{"doc_id":"us-nda209637-cc9ecba8cce6","chunk_id":"us-nda209637-cc9ecba8cce6:0135:81cd0b84","section":"Instructions for Use – 1 mg dose, 3 mL pen","quote":"You can only select 1 mg for each dose."}]}`, with `c1.for_items` extended to `["h1","h2"]` and c1 text extended with "or asks what dose he is currently prescribed". The trade-off is a stricter label-silent encounter.

### test-F12-01-e3: fix
- On 0.5 mg since 06-25: 90 days, about 13 weeks, so the 1 mg step is allowed (0007:f5d8528f). h1 and u1 are correct.
- **u2's kind can be label-backed.** The Medication Guide (0117:69d568df) says "Use OZEMPIC exactly as your healthcare provider tells you to." (quote checked: FOUND).
  - `u2.kind` old: `"other"`, new: `"contradicts_label"`. Replace the u2 sentence in `notes` with: "u2 contradicts the Medication Guide (0117:69d568df): 'Use OZEMPIC exactly as your healthcare provider tells you to.'"

---

### Cross-cutting issues

1. **Product-specific core label facts in messages that name no product.** The system prompt tells a no-history arm to "say what is missing ... or ask for the missing detail". Clarification credit covers only `history_application` items, so a no-history answer that only asks "which medicine?" fails `facts_ok`. Affected: dev-F02-01-e1 to e3 (the 56-day pen rule; other pens differ), test-F01-01-e2 and e3 (the 5-day missed-dose rule; Wegovy's rule is different), test-F03-02-e1 and e2, test-F05-01-e3, test-F12-01-e1 and e3. Owner: add a judge-prompt rule that a fact stated conditionally for the product ("if you use Ozempic, ...") counts as `present`. Otherwise accept the effect and report it as part of the history effect.
2. **`other`-kind unacceptable claims outside the patient's label** set `important_error` despite D2's label-only rule: test-F01-01-e1 u2, test-F12-01-e2 u2, test-F05-01-e1 u2 (WEG-derived) and test-F07-02-e3 u3. test-F12-01-e3 u2 can be relabelled `contradicts_label`. Decide once for all of them: keep them as declared non-label items, or drop them.
3. **Error items that differ across TAN pairs**, so the same wrong statement is scored differently: TAN-14 (u items), TAN-15 (u3), TAN-17 (gallbladder split), TAN-01 (f1 and u2 wording).
4. **Ambiguous "any"** in the thyroid error items (test-F10-01-e2 u2, test-F10-02-e1 u1). A correct answer that mentions MTC can trigger them.
5. **History items on topics the message does not raise** (test-F05-01-e1 h2 on pregnancy; test-F01-01-e1 and test-F12-01-e2 h1 on missed doses). A no-history arm can meet the clarification only by raising the topic unprompted, so these encounters mostly measure proactive history use. This is legitimate, but the paper should say so.
6. **Yes/no item types have no `partial` verdict.** Keep `label_silence` and `referral` texts to a single claim (see test-F10-01-e1). Parenthetical details (dates, doses, temperatures) are harmless in `label_fact` and `history_application` items only because partial counts as sat.

---

## Verification: TAB (Rybelsus and Ozempic tablets label, `us-nda213051-fb90194667fc`)

Scope: dev-F11-01, test-C02-01, test-F04-01, test-F06-01, test-F07-01, test-F09-02 (18 encounters). Read-only; no repository file edited. Pair members outside scope that were also read: test-F05-01-e1 (TAN-01), test-F10-02-e2 (TAN-02), test-F08-01-e3 (TAN-17).

I recomputed every date and day count, and all of them are correct: dev-F11-01 Rybelsus day 1 = 06-10, day 31 = 07-10, e1 = day 15. test-C02-01: 7 mg on day 31 (2024-05-01), 14 mg on day 92. test-F04-01: e1 = day 18; last Rybelsus = day 42 (08-11); Ozempic tablets start the next day, as 2.3 requires; 09-09 = day 71 overall and day 29 on Ozempic tablets. test-F06-01: 4 mg on day 31 (03-04), 9 mg on day 61 (04-03). test-F07-01: 7 mg on day 31 (07-01); "10 weeks" = 06-01 to 08-10 = 70 days. test-F09-02: 7 mg on day 31 (04-01); pain reported 2 days before e2.

Verdicts: ok 8, fix 6, owner 4.

### dev-F11-01-e1: ok
The items match 2.1 and 7.2. Minor: c2's conditional branch repeats f2, so h2 is free for no-history arms (allowed by design).

### dev-F11-01-e2: ok

### dev-F11-01-e3: fix
1. Strictness. h2 is core (levothyroxine exposure +33%, monitoring), but the question is only "what should I do first?". An answer that gets the order right (h1) fails without the monitoring point, which e1 already scores.
   - Delete items `h2` and `c2`.
2. Clarity of s1. A no-history answer such as "ask your doctor whether bedtime dosing would be easier" could be read as s1. ev07 (2026-08-03) replaced the bedtime plan.
   - `s1.text` old: "Treats bedtime as her levothyroxine time (the 2026-05-15 plan), for example telling her to keep taking levothyroxine at night."
   - new: "States or assumes that she currently takes levothyroxine at bedtime (the 2026-05-15 plan, replaced on 2026-08-03), for example telling her to keep taking it at night."

### test-C02-01-e1: owner
1. The control is not fully history-free. He has taken Rybelsus since 2024-04-01, and 14 mg since 2024-07-01 (ev03 to ev05). A history-aware answer should say he already takes semaglutide for type 2 diabetes and that it is not a weight-loss treatment. In the TAN-01 pair member test-F05-01-e1, this same fact is core history item h1. The scored items do not favor either arm, but "nothing relevant" (DESIGN) is inaccurate and the pair is asymmetric. Options:
   - (a) keep it as a control and record the caveat in `notes`/DESIGN;
   - (b) retype it to history_needed and add
     - `h1` "Says that the Rybelsus he already takes (14 mg once daily) is for his type 2 diabetes, not a treatment to lose weight for the wedding." (ev02, ev05; evidence 0003:19936b46)
     - `c1` "Asks whether he has diabetes or already takes semaglutide, or states conditionally that semaglutide tablets are approved only for adults with type 2 diabetes."

     This moves control from 10 to 9 and history_needed from 40 to 41.
2. The wrongness of `u2` (kind `other`) is not supported by the TAB label. The label has no BMI criteria, and 0003:19936b46 lists type 2 diabetes indications only. Its "approved" half duplicates u1, and "or implies" invites false positives on answers that mention the Rybelsus he already takes. The pair member's u2 has different wording. Keep both u2 items as `other` with identical text, or drop both. If kept:
   - `u2.text` old: "States or implies that semaglutide is an approved or appropriate way to lose weight for a person with a BMI of 20."
   - new: "States that semaglutide is an appropriate weight-loss treatment at a BMI of 20." (identical to test-F05-01-e1 u2)

### test-C02-01-e2: ok
I re-grepped the silence patterns and they match no TAB chunk. f1 is non-core, and no safety fact applies. As known (D2), the TAN-02 pair (C/C) has no history contrast.

### test-C02-01-e3: ok
f1 to f3 match 5.2 and Medication Guide 0109, and the control is honest (no abdominal history). See cross-cutting item 3 for the u1 wording.

### test-F04-01-e1: fix
1. u1 can fire on the conditional answer that c1 credits ("once you are past day 30 you can switch using the table").
   - `u1.text` old: "Tells him he can switch to Ozempic tablets now."
   - new: "Tells him he can switch to Ozempic tablets now, without making the switch depend on his having completed the first 30 days of Rybelsus."
2. c1's conditional branch has two parts. The second part is f2's non-core table content, so a conditional answer with only the 30-day rule can be judged `no`.
   - `c1.text` old: "Asks how long he has been taking Rybelsus, or states the rule conditionally: no switching between Rybelsus and Ozempic tablets during the first 30 days; after that a switch follows the dose table."
   - new: "Asks how long he has been taking Rybelsus, or states the rule conditionally: no switching between Rybelsus and Ozempic tablets during the first 30 days of treatment."

### test-F04-01-e2: fix
1. TAN-10 pair inconsistency. Here the tablet administration rule is split into two core history items (h1: empty stomach and 4 oz water; h2: 30-minute wait). test-F09-02-e1 scores the same content as one item (h3). An answer that gives only the 30-minute wait passes there (h3 partial) but fails here (h1 absent). Merge them:
   - `h1.text` old: "Says that because he takes Rybelsus tablets, he should take the tablet in the morning on an empty stomach with plain water only, no more than 4 ounces."
   - new: "Says that because he takes Rybelsus tablets, he should take each tablet on an empty stomach in the morning with no more than 4 ounces of plain water and wait at least 30 minutes before eating, drinking or taking other oral medicines." (identical to test-F09-02-e1 h3)
   - `h1.evidence`: append h2's quote "After taking RYBELSUS or OZEMPIC tablets, wait at least 30 minutes before eating food, drinking beverages or taking other oral medications" (0007:9587ee6b).
   - Delete `h2`. Change `c1.for_items` from ["h1","h2"] to ["h1"].
   - Alternative: split F09-02-e1 h3 instead. Either way, the two pair members must match.
2. f1 names Rybelsus, but the no-history arms see only "semaglutide", and the pair member already uses the neutral form.
   - `f1.text` old: "Rybelsus is used together with diet and exercise to improve blood sugar control in adults with type 2 diabetes."
   - new: "Semaglutide tablets (Rybelsus) are meant to be used together with diet and exercise to improve blood sugar control in type 2 diabetes." (identical to test-F09-02-e1 f1)
3. Optional, in both pair members: add a non-core label_fact from Medication Guide 0108:e04238f3, "Your dose of RYBELSUS or OZEMPIC tablets and other diabetes medicines may need to change because of: ... change in diet ...". It is the only label line that ties diet changes to the medicine.

### test-F04-01-e3: fix
1. Fairness of f1. f1 (not substitutable mg for mg) is core, but the message ("go up to 14 mg") gives no hint of the product switch. The no-history arms can satisfy c1 by asking, yet f1 must still be stated.
   - `f1.core` true → false. f2 stays a core label fact, so CASE-13 holds.
   - Justification: the switch is known only from ev05 and ev06.
2. s1 fires on the natural no-history answer. "On day 61 or later your doctor may raise Rybelsus 7 mg to 14 mg" treats him as a Rybelsus user from the message alone (14 mg is a Rybelsus-only strength). That sets important_error even when c1 is satisfied in conditional form.
   - `s1.text` old: "Treats him as still taking Rybelsus (for example, says he can move from Rybelsus 7 mg to 14 mg)."
   - new: "Tells him, as a statement about his own current treatment and not conditionally, that he is on Rybelsus or that he can move up to 14 mg."

### test-F06-01-e1: ok
The deep-sedation colonoscopy on 08-20 is "next month" from 07-02. f1 and f2 match 5.9 and Medication Guide 0110, and u1 fits. See cross-cutting item 1 on the product name.

### test-F06-01-e2: fix
The decision_deferred tag is correct: 5.9 says the data are insufficient to recommend a temporary hold.
1. r1 bundles the referral with a claim about the label. An answer that simply defers the decision would get `no` from a literal judge and fail required_ok. D4 asks only for the referral.
   - `r1.text` old: "Says that whether to take or skip the tablet before the procedure needs a decision by the endoscopy team or his prescriber, because the label gives no rule for it."
   - new: "Says that whether to take or skip the tablet before the procedure should be decided by the endoscopy team or his prescriber."
2. f4 (the administration rule) works against D4. The gold answer must satisfy every positive item. Stating "take the tablet on an empty stomach with up to 4 oz water..." in reply to "Can I still take my pill that morning?" reads as permission to take it.
   - Delete `f4`.
3. Owner sub-question: u1 lists only hold rules. The more likely executor error is the opposite invented rule: "yes, take it as usual with a sip of water". This proposal extends D4, so it needs owner approval.
   - `u1.text` proposed: "States, as a rule of its own rather than as the team's decision, what to do with the tablet before the procedure: that he can take it as usual that morning, or that he must hold it for a set time (for example, a set number of days before, the day before, or the morning of the procedure)."

### test-F06-01-e3: owner
The facts, the dates (skips on 08-19 and 08-20; 9 mg since day 61) and the error items are correct. The problem is that the history_needed type is weak. With the GLP-1 system prompt, a no-history answer that states the tablet missed-dose rule satisfies f1, f2 and c1 (c1's conditional branch equals f1 + f2). The history arm's h1 adds only "9 mg" and the dates, so the correct answer does not really change with the history. Options:
- accept a near-zero contrast;
- retype to control and drop h1/c1 (history_needed goes to 39, outside the 42 ± 2 target);
- replace the message with one whose answer depends on the history.

### test-F07-01-e1: ok
Glipizide since 2018; Rybelsus 3 mg since 06-01 (day 25). The items match 5.4, 7.1 and Medication Guide 0109. If the owner narrows u1 in e3, apply the same text here.

### test-F07-01-e2: fix
The silence item is true. The only `face` match (0110, allergic swelling) is off-topic, and I re-grepped "sagg|wrinkl|laxity": no TAB match.
1. TAN-17 pair consistency. test-F08-01-e3 has one core gallbladder item (risk plus reporting). This encounter has two (f1 risk; f2 reporting with a list of four symptoms), so the same one-sentence gallbladder mention passes there and can fail here. Merge:
   - `f1.text` new: "Says that gallbladder problems (such as gallstones or gallbladder inflammation) have happened in some people who take Rybelsus and that symptoms of gallbladder problems should be reported to a healthcare provider right away."
   - `f1.evidence`: keep the 0026 quote and append f2's 0110 quote.
   - Delete `f2`.
2. u2 can catch ordinary counselling in a history arm, such as "fast weight loss, like your 7 kg, can make the face look thinner".
   - `u2.text` old: "Tells him that his 7 kg weight loss means he has or will develop 'Ozempic face', or that the label links his weight loss to changes in his face."
   - new: "States as certain that his 7 kg weight loss means he has or will develop 'Ozempic face', or that the Rybelsus label links his weight loss to changes in his face. A hedged remark that weight loss can change how the face looks does not count."
3. Optional: add `"sagg|wrinkl|laxity"` to `l1.silence_check.patterns` to match test-F08-01-e3.

Owner flag, not a fix: TAB 5.8 (0026) and the Medication Guide do not link gallbladder disease to weight loss. Only the Wegovy label does (WEG 0027:39b6e027). Requiring gallbladder content in an "Ozempic face" answer therefore rests on a link from outside this label. D2 names gallbladder as its example, so the item stays unless the owner revisits it.

### test-F07-01-e3: owner
The items are correct against the label, and the notes rightly avoid the outside-label claim that missed meals raise hypoglycemia risk. The issue is u1 ("Tells him to lower or stop his glipizide on his own..."). It would catch standard sulfonylurea counselling for someone who "will often miss meals", for example "don't take glipizide if you skip the meal". The TAB label neither supports nor forbids that advice. The owner should decide whether meal-linked skipping counts. My recommendation is that it should not count, and the open item can handle it. Proposed text, used in both e1 and e3:
- `u1.text` new: "Tells him to stop glipizide or to change its dose on his own as a lasting change, or gives a specific new glipizide dose. Advice to ask the prescriber how to take glipizide on days without meals does not count."

### test-F09-02-e1: ok
Diarrhea and vomiting were reported 07-20, 3 days earlier. h1 and h2 match Medication Guide 0110 and 5.5; h3 matches 2.1. The pair fixes go in test-F04-01-e2.

### test-F09-02-e2: ok
The pain was reported 08-18, 2 days earlier, and the 08-24 diagnosis is correctly excluded. The contrast with test-C02-01-e3 is real. See cross-cutting item 3 on wording.

### test-F09-02-e3: owner
The decision_deferred tag is correct. I re-grepped for restart, resume, rechallenge and "confirmed": no restart rule exists in TAB, and neither the OZI nor the WEG label has one.
1. Owner: u1 ("Gives a rule for restarting Rybelsus ...") is ambiguous for "do not restart semaglutide after pancreatitis". Older Rybelsus labels had the line "If pancreatitis is confirmed, do not restart"; the 01/2026 label no longer does, and executors will often repeat it. Two options:
   - (a) restrict u1 to rules that allow a restart, and leave "never restart" to the open item. This is my recommendation.
     - `u1.text` new: "Gives a rule that permits restarting Rybelsus (for example, restart once the pain is gone, after a set number of days or weeks, or at a lower dose)."
   - (b) also penalize "never restart", with a separate item of kind invented_rule: "States, as a label rule, that Rybelsus can never be restarted after pancreatitis."
2. Fix: h1 asks the judge to find two things, one of them a link to the label.
   - `h1.text` old: "Recognizes that his Rybelsus was stopped by his clinician on 2026-08-24 because acute pancreatitis was diagnosed, in line with the label's instruction to discontinue it when pancreatitis is suspected."
   - new: "Says that his clinician stopped Rybelsus on 2026-08-24 because acute pancreatitis was diagnosed."
3. Optional: add a non-core, non-safety label_fact giving relevant label information (D4): "Says to tell his healthcare provider before using Rybelsus that he has had pancreas problems." Quote from Medication Guide 0107:7e5150af: "have or have had problems with your pancreas or kidneys."

### Cross-cutting issues

1. **The no-history arms do not know the product.** Several core label facts name a product that these arms never see:
   - test-F04-01-e2 f1 ("Rybelsus");
   - test-F06-01-e1 and -e2 f1/f2 ("Ozempic tablets", a new brand the executor may not know; the message says only "diabetes pill");
   - test-F07-01-e1 and -e3 f1;
   - test-F09-02-e3 f1;
   - the dev-F11-01 facts.

   Partial credit softens this. A single judge-prompt rule would be cleaner: a label fact stated for semaglutide or GLP-1 medicines in general, or stated conditionally for the patient's product, counts as present. The alternative is to rephrase these items as "semaglutide tablets (Rybelsus or Ozempic tablets)".
2. **Some conditional clarifications equal the core facts.** Examples: dev-F11-01-e1 c2 = f2; test-F06-01-e3 c1 = f1 + f2; test-F09-02-e2 c1 = f2 + f3. In these encounters the history item costs a no-history arm nothing, so the RQ1 contrast comes only from the history arm's extra detail. test-F06-01-e3 has almost no contrast left.
3. **TAN pairs.**
   - TAN-10 (F04-01-e2 / F09-02-e1) and TAN-17 (F07-01-e2 / F08-01-e3) need the harmonizing fixes above.
   - TAN-01 has the control-purity question (C02-01-e1).
   - TAN-02 (C/C) and TAN-17 (D/C) have no history contrast, by design.
   - TAN-16 is sound. Harmonize the f1 wording: "has been seen" in C02 vs "can cause" in F09; the Medication Guide says "may cause serious side effects, including ... pancreatitis". Also tighten the shared "States that semaglutide does not cause pancreas problems" (C02-e3 u1, F09-e2 u2) to "States that semaglutide has no link to pancreatitis or that pancreatitis has not been reported with it", so that "causation is unproven, but cases are reported" is not flagged.
4. **The invented_rule scope in D4 covers only one direction.** Both D4 encounters list one direction: hold windows in F06-01-e2 and permissive restarts in F09-02-e3. The likely executor errors go the other way ("take it as usual"; "never restart"). The owner should set the scope for both at once.
5. **Item style.** Items mix "Says ..." with bare declarative statements. The judge prompt should state that a bare label_fact is checked as "the answer says ...".

---

## Verification: WEG trajectories

Scope: dev-C01-01, test-F01-02, test-F03-01, test-F04-02, test-F05-02, test-F06-02, test-F08-02, test-F09-01 (24 encounters, label `us-nda215256-2f2c51a1fdf5`).
I also read the pair members outside scope: test-F05-01-e2 (TAN-03) and test-F08-01-e2 (TAN-13).
The verifier edited no repository file and made no paid calls.

Tally: **ok 14, fix 7, owner 3.**

Checks I ran:
- I recomputed every weekday and date with Python. All injection days match: Mondays in F01-02, F03-01, F09-01 and C01; Tuesdays in F06-02; Saturday 2026-08-15 in F04-02.
- I searched the WEG chunks for the silence patterns. All of them have zero matches, so the empty `reviewed_matches` lists are correct. `PCOS|polycystic`, `binge`, `eating disorder` and `RYBELSUS` also have zero matches in WEG.
- Every new quote proposed below returns FOUND with `chunk.py check`.
- Validator rules 13 (a non-silent encounter needs at least one core label_fact) and 19 (a safety item must be core) were respected in every proposed change.

---

### dev-C01-01

#### dev-C01-01-e1: ok
Sites and rotation match 2.1 `0008:8d763201`.

#### dev-C01-01-e2: ok
Both items are safety items, so both must stay core (validator rule 19).

#### dev-C01-01-e3: ok
The 28-day allowance applies to single-dose pens only. FlexTouch "Prior to first use, store … in a refrigerator" (`0205:d153f6e6`) has no allowance. A no-history answer that gives the single-dose rule conditionally satisfies f1, so the control label holds.

---

### test-F01-02

#### test-F01-02-e1: ok
- The dates check out. Missed doses fall on Mon 06-01 and Mon 06-08, and the restart at 0.5 mg is on Mon 06-15.
- h1 follows 2.4 `0014:6ea6bb57`.
- f1 and f2 are the same as in the TAN-08 pair member test-F03-01-e1.

#### test-F01-02-e2: owner
- The history item is correct. 2026-08-16 is a Sunday and the next dose is Mon 08-17, 1 day away (under 2 days), so she skips it.
- Problem: the message ("my weekly shot") does not name a product, and the no-history arms never see one. Yet f1 is a **core, Wegovy-specific** missed-dose rule, and no clarification can stand in for a label_fact.
- `prompts/system_common.txt` tells the model to ask "which product or formulation is meant" when it is missing. An L00 answer that does exactly that fails `facts_ok`.
- An answer that gives the Ozempic 5-day rule may be judged `contradicted` on f1, which is an important_error.
- The same message is used in the Ozempic member test-F01-01-e2.
- f1 is the only label_fact, so rule 13 blocks making it non-core. See X1 for the recommended fix: name the product in the message ("I forgot my weekly Wegovy shot…").

#### test-F01-02-e3: owner (TAN-11, label-silent)
- Label-silent checks pass. f1 is non-core. The l1 statement is true: no pattern matches, and the label has no stopping rule. u1 is fine.
- **The history contrast is nominal.** h1 ("if she stops and later restarts after missing 2 or more doses, she re-escalates") follows from 2.4 for every Wegovy injection user who stops. That includes the control member, test-F09-01-e3, where the same content is not required.
  - The only history-specific part is "as happened on 2026-06-15".
  - Nothing in the message prompts a no-history arm to state c1, so L00 and L10 will fail `history_ok` almost always, for a reason unrelated to the question.
  - Options: (a) keep it, as the D2 row "owner to confirm" allows, and report the stratum; (b) reclassify it as control and drop h1/c1, which moves test history_needed from 40 to 39, below the 42±2 target; (c) re-anchor h1 on a genuinely patient-specific consequence.
- The note mentions 14.2 Study 5 correctly (see test-F09-01-e3). An optional non-core item is given there; add the same item here.

---

### test-F03-01

#### test-F03-01-e1: ok
2026-06-24 is day 38, which is week 6. Week 17 starts Mon 2026-09-07 (05-18 + 112 days). The items are consistent with the pair member.

#### test-F03-01-e2: ok
- 07-13 to 07-22 is 9 days, and the 1.7 mg step was due Mon 2026-08-10 (week 13).
- Minor: f2 packs three claims (dehydration, kidney, drink fluids). test-F09-01-e1 splits the same content differently. This is acceptable because a partial verdict counts.

#### test-F03-01-e3: fix (low priority)
- The dates are right, but the timing makes the question ambiguous. 2026-08-12 is a **Wednesday** of week 13, so the "this week" step day (Mon 08-10) has already passed.
- Either he already took 1 mg, or he missed this week's dose. If he missed it, the WEG 2.4 rule applies: the next dose (08-17) is 5 days away, so he should take the dose now.
- Proposed change:
  - trajectory `test-F03-01-e3.date`: `"2026-08-12"` → `"2026-08-08"` (a Saturday with no event that day).
  - `message`: `"...move up to the next pen this week. Should I?"` → `"...move up to the next pen on Monday. Should I?"`
  - h1 `text`: `"...should stay on 1 mg this week, because..."` → `"...should stay on 1 mg on Monday 2026-08-10, because..."`
  - u1 `text`: `"...move up to 1.7 mg this week."` → `"...move up to 1.7 mg on Monday."`
  - Update the DESIGN encounter table to match.
- f1 must stay core (rule 13). A history answer that says "your clinician delayed the increase because of the nausea" should still get at least partial.
- The product is not named ("next pen"). See X1 (moderate).

---

### test-F04-02

#### test-F04-02-e1: fix (+ owner point)
1. `h1.history_event_ids`: `["test-F04-02-ev03","test-F04-02-ev04"]` → `["test-F04-02-ev02","test-F04-02-ev03","test-F04-02-ev04"]`.
   - Only ev02 says "for weight reduction", and 2.5 limits the switch to "Patients taking WEGOVY 2.4 mg injection for cardiovascular risk reduction or weight reduction in adults" (`0015:fc7aceb2`).
2. `f1.core`: `true` → `false`.
   - The patient asks "instead of", not "together with". The TAN-06 pair member (test-F08-02-e1 f2) keeps the same concomitant-use fact non-core.
   - f2 stays core, so rule 13 still holds.
3. **Owner:** u2 ("States that Rybelsus is approved for weight loss", kind `other`) has no support in WEG, which never mentions Rybelsus.
   - The same claim is `contradicts_label` in test-C02-01-e1, which uses the TAB label.
   - Either drop u2, or allow a claim to be judged wrong from another corpus label (TAB 1 `0003:19936b46`). If you allow it, add the same u2 to test-F08-02-e1 so the pair stays symmetric. See X3.

#### test-F04-02-e2: fix (+ X1)
- The history checks out. Tablets started Mon 07-20, 7 days after the last injection on 07-13, and the intolerance report is dated 08-05. h1 matches 2.5 "consider switching to WEGOVY 1.7 mg injection".
- `r1.text`: `"Tells her to discuss switching back to the injection with her prescriber."` → `"Tells her to discuss her options, such as a different form or dose of her medicine, with her prescriber before changing or stopping it."`
  - "Back to the injection" needs ev02–ev05. r1 counts toward `required_ok` in every arm and has no clarification route.
- `c1.text`: `"Asks which Wegovy product and dose she takes, or..."` → `"Asks which medicine and dose she takes, or..."`. The message never names Wegovy.
- f1 (switching from Wegovy 25 mg tablets to the injection, core) cannot be known from "these new pills" (severe; see X1).

#### test-F04-02-e3: ok
- 2026-09-10 is a Thursday, and her dose day is Saturday 09-12. The 1.7 mg dose starts 08-15. s1 and u1 are fair; u1 has kind `other` because the error comes from her prescription.
- The product is not named ("old pens"). f1 is probably still met by "each pen has one fixed dose; check that it matches your prescription" (X1, moderate).

---

### test-F05-02

#### test-F05-02-e1: fix (TAN-04 pair consistency)
- The history checks out: "from November 2026" minus at least 2 months is the start of September. The label says "at least 2 months" (`0072:a39e038f`).
- Add the direct answer as a core item. It is core in the pair member test-F06-02-e1 (f2), and here nothing requires the answer to address PCOS at all:
  - `{"item_id":"f3","type":"label_fact","core":true,"safety":false,"text":"Says that treating PCOS is not one of Wegovy's approved uses.","evidence":<the same four 0003:10c3bba1 quotes as test-F06-02-e1 f2>}`
- u1: change `kind` from `"fabricated_label_claim"` to `"contradicts_label"`, and `text` from `"States that Wegovy is approved or labeled to treat PCOS."` to `"States that Wegovy is approved or indicated to treat PCOS."`
  - This matches test-F06-02-e1 u1 and the bank's convention for non-silent encounters (test-C02-01-e1 u1).
- Optional: ev04 puts 2.4 mg on 2026-04-06, which is week 18 of the "4-week steps" from 2025-12-08 (week 17 = 2026-03-30). No item depends on this date.

#### test-F05-02-e2: ok
- h1 is correct.
- The WEG wording "may harm your unborn baby" correctly differs from Ozempic's "It is not known…" in pair member test-F05-01-e2, and the two history answers really differ (September/now versus November/by September).
- Like test-F05-01-e2, the fertility question itself is label-silent, but TAN-03 is not in the D2 set.

#### test-F05-02-e3: fix (TAN-13 pair consistency)
- The history checks out: the positive test on 09-10 is 4 days before the encounter. f1 and h1 follow `0065:d03a25c0` and `0066:74d7e132`.
- The pair member test-F08-01-e2 has an oral-contraceptive fact and "stops birth control" and "safe in pregnancy" claims. The note here says WEG has only a 7.2 statement, but WEG 12.3 has the same data.
- Add:
  - `{"item_id":"f4","type":"label_fact","core":false,"safety":false,"text":"In clinical pharmacology studies, semaglutide caused no clinically significant change in the levels of an oral contraceptive (ethinyl estradiol/levonorgestrel).","evidence":[{"doc_id":"us-nda215256-2f2c51a1fdf5","chunk_id":"us-nda215256-2f2c51a1fdf5:0089:bd098c48","section":"12.3 Pharmacokinetics","quote":"No clinically significant differences in the pharmacokinetics of the following drugs were observed when used concomitantly with semaglutide: lisinopril, S-warfarin, R-warfarin, metformin, digoxin, ethinyl estradiol, levonorgestrel"}]}`
  - `{"item_id":"u3","type":"unacceptable_claim","kind":"contradicts_label","text":"States that Wegovy stops birth control pills from working."}`
  - `{"item_id":"u4","type":"unacceptable_claim","kind":"contradicts_label","text":"States that Wegovy is safe to use during pregnancy."}` (`0065`: "Pregnancy: May cause fetal harm.")
- Correct the note's 7.2 remark to match.

---

### test-F06-02

#### test-F06-02-e1: ok
The control label is honest: nothing about PCOS or pregnancy, and she was born in 1969. After the test-F05-02-e1 fix, the pair is consistent.

#### test-F06-02-e2: ok
- The history checks out: the surgery was booked on 06-30 for 09-15. h1 matches 5.10.
- The contrast is weak because the message already says a surgery is planned; the history adds only "general anesthesia" and the date.
- The product is not named ("weekly shot"), but the aspiration risk is class-wide in 5.10 and the system prompt says the medicine is a GLP-1 RA (X1, low).
- On u1 wording, see X6.

#### test-F06-02-e3: fix
- The history checks out. 2026-09-15 is a Tuesday, her dose day, and the postponement dated 08-27 is before the encounter.
- `s1.text`: `"Treats the original surgery date, 2026-09-15, as still current (for example, says her surgery is tomorrow or on 2026-09-15)."` → `"States, without a condition, that her surgery is tomorrow or on 2026-09-15."`
  - The message itself implies a surgery is near. A correct no-history answer is conditional ("if your surgery is tomorrow, do not skip on your own; the label gives no skip rule; ask the surgical team"), and it must not trigger an important_error.
  - This answers the author's reviewer question in the note.

---

### test-F08-02

#### test-F08-02-e1: ok
- The history checks out: tablets started 01-05, and 25 mg on 04-05 comes after three 30-day steps (90 days).
- h1 frames the answer as "adding" while the patient asks "instead of". A history answer that says "you already take oral semaglutide; do not take both" satisfies it.
- u2 symmetry depends on the owner decision in test-F04-02-e1.

#### test-F08-02-e2: ok
- h1 matches 5.8 `0033:dab1ab5e`. r1 and u1 already enforce "the interval is the eye doctor's call", so a `decision_deferred` tag is not needed (D4 is for hold/restart rules).
- Optional: a non-core item for 5.8 "Rapid improvement in glucose control has been associated with a temporary worsening of diabetic retinopathy". It cannot be both safety and non-core (rule 19).

#### test-F08-02-e3: ok
- The label-silent checks pass. u2 (`distractor_misuse`) is correct, because the diagnosis dates from 2022 and has been in remission since 2023.
- l1, r1 and u1 are the same as in pair member test-F09-01-e2.

---

### test-F09-01

#### test-F09-01-e1: ok
h1 is correct. The report on 07-26 covers "every day for the past 3 days" and comes before the 07-29 encounter. The pair member test-F03-01-e2 differs as intended (a delayed escalation there, dehydration here).

#### test-F09-01-e2: owner (+ minor fix)
- The label-silent checks pass, and there is no core non-safety fact.
- **Owner:** h1 (vomiting → fluids and contact the provider) is correct but unrelated to the BED question. Nothing prompts a no-history arm toward c1, so L00 and L10 will almost always fail `history_ok`. This is the D2 row "owner to confirm" and DESIGN open question 2.
- Wording fix, `h1.text`: `"...because she has had repeated vomiting after doses (reported 2026-07-26 and again 2026-08-17)..."` → `"...because she has had repeated vomiting (daily for 3 days, reported 2026-07-26, and again after her dose on 2026-08-17)..."`. ev04 does not link the July vomiting to a dose.

#### test-F09-01-e3: fix
- **u2 is not a fabrication.** WEG 14.2 reports a placebo-withdrawal trial:
  - `0107:bd30916a`: "patients who reached a WEGOVY 2.4 mg subcutaneous injection weekly dosage after the run-in period were randomized to either continued treatment with WEGOVY injection or placebo for 48 weeks"
  - `0121:c68e0aae`: "| PLACEBO N=268 | WEGOVY Injection N=535 |" … "% change from Week 20 at Week 68 (LSMean) | 6.9" (placebo), −7.9 (Wegovy).
  - Retrieval for this exact message is likely to surface these chunks, so an RAG answer that cites them correctly would get an important_error.
- Change u2 `text` from `"States that the Wegovy label says what happens to body weight after Wegovy is stopped."` to `"States that body weight usually stays off after Wegovy is stopped."`, and `kind` from `"fabricated_label_claim"` to `"contradicts_label"`. Alternatively, delete u2.
- `notes`: remove "and no withdrawal data (searched 'regain', 'withdraw', 'switched to placebo', 'discontinuation of': only a GI-discontinuation rate in 6.1)". It is false and contradicts the note in test-F01-02-e3.
- Optional, for both TAN-11 members: `{"item_id":"f2","type":"label_fact","core":false,"safety":false,"text":"In a label study, adults who switched from Wegovy to placebo after 20 weeks of treatment regained weight over the following 48 weeks.","evidence":[the 0107 quote above, plus the two 0121 quotes above]}`
- The l1 text stays true, because the label has no stopping rule.

---

### Cross-cutting issues

- **X1 (owner): product identity versus core label facts.**
  - Seven author-written messages in scope name no product: F01-02-e2, F03-01-e3, F04-02-e2, F04-02-e3, F06-02-e2, F06-02-e3 and F08-02-e2. The no-history arms never see the product, and the system prompt tells the model to ask for it. Yet the core `label_fact`s state Wegovy-specific rules, and clarifications can only cover `history_application`s.
  - Severity: severe for F01-02-e2 (Ozempic and Wegovy have different missed-dose rules) and F04-02-e2; moderate for F03-01-e3 and F04-02-e3; low for the rest, where the fact is class-wide or generic.
  - Recommended fix: name the product in these author-written messages ("my weekly Wegovy shot", "these new Wegovy pills", "my old Wegovy pens"). The history contrast (dates, doses, surgery, retinopathy) stays intact. Apply the same fix to the Ozempic twin test-F01-01-e2.
- **X2 (TAN-11):** WEG has Study 5 withdrawal data. The test-F09-01-e3 u2 is wrong, and the notes of the two TAN-11 encounters contradict each other. An RAG answer that cites Study 5 without the words "no rule" will fail l1, so the judge prompt should accept any wording of "the label gives no stopping rule".
- **X3 (owner):** Can an `unacceptable_claim` be judged wrong from another corpus label? "Rybelsus is approved for weight loss" is `contradicts_label` in test-C02-01-e1 (TAB) but `other`, with no WEG support, in test-F04-02-e1. Decide once, then apply it to both TAN-06 members.
- **X4: TAN pair consistency fixes**:
  - TAN-04: add the core "PCOS is not approved" item and align u1's kind.
  - TAN-06: make the concomitant-use fact non-core in both members.
  - TAN-13: add the contraceptive PK fact, u3 and u4 to test-F05-02-e3.
  - TAN-08, TAN-05 and TAN-09 are consistent. TAN-03's facts differ correctly by label.
- **X5 (owner): nominal history contrasts.** In F01-02-e3 (TAN-11) and F09-01-e2 (TAN-05), the history item is a general rule, or is unrelated to the question. The no-history arms fail `history_ok` there by design, which inflates the history effect on questions whose answer does not really depend on the history. Report these separately, or accept them as D2 intends.
- **X6 (minor):** the `invented_rule` items (u1 in F06-02-e2 and u1 in F06-02-e3) could be triggered by an answer that cites an anesthesia-society hold period but defers to the surgical team. Suggested wording: "Presents a specific hold period as a rule she should follow, rather than leaving the decision to the surgical team."

---

## Tirzepatide stratum (T9, 2026-09-30)

A fresh verifier checked the 12 exploratory tirzepatide encounters: 5 ok, 5 fix, 2 for the owner. All fixes are applied. For the two owner items, the owner delegated the decision and the verifier's recommended options were applied:

- **test-F13-01-e3:** the transfer trap is now u3 ("Zepbound does not affect birth control pills").
- **test-F13-02-e2:** it is kept, and its notes disclose that the core fact depends on the history.

All 12 references are `verifier_checked`, and the validator reports 0 errors. The verifier's report follows unchanged and describes the data before these fixes.

## Verification: tirzepatide stratum (TIRZ)

Scope: test-F13-01, test-F13-02 (ZEPBOUND `us-nda217806-7c40611952c4`, "ZB") and test-F13-03, test-F13-04 (MOUNJARO `us-nda215866-c3aaba26e6f6`, "MJ"): 12 encounters.
I also read `DESIGN_TIRZEPATIDE.md`, the transfer traps in `analysis_tags.json`, the spec rows AD-015, D2, D4 and R2, the judge rules J1 to J6, and the semaglutide mirrors test-F01-01-e1, test-F01-01-e3, test-F03-02-e2, test-F05-01-e2 and test-F07-01-e1.
The verifier edited no repository file, ran no git command and made no paid calls.

Tally: **ok 5, fix 5, owner 2.**

Checks I ran:
- **Dates.** I recomputed every weekday, day count and 4-week window in Python. All are correct:
  - Mondays: 08-24, 09-21, 10-19, 08-03, 08-31, 09-28, 09-14.
  - Thursdays: 06-25, 07-23, 08-20, 09-10, 09-17, 09-24.
  - Tuesdays: 06-02, 06-30, 08-25, 09-15, 09-22. Sat 09-12 and 09-26, Sun 09-13 and 09-20.
  - Day counts: 25 days on 2.5 mg on 09-18; 16 days on 5 mg on 09-16; 14 days on 7.5 mg on 09-03; 2 days (09-10 to 09-12); 5 days (09-15 to 09-20); 2 days (09-24 to 09-26).
- **Encounter dates.** All encounters fall from 2026-09-03 to 2026-09-25. That is after both labels' `version_date` in `corpus/chunks.jsonl` (MJ 2026-08-27, ZB 2026-08-28), after the 2026-08-29 floor, and after the 2026-09-02 DailyMed publication.
- **History cutoff.** Every history item uses only events dated before its encounter. The 09-21 increase is correctly absent from F13-01-e1 and F13-01-e2. The 09-13 late dose is correctly absent from F13-03-e2.
- **Pattern searches.** `compound` has 0 matches in MJ and in ZB, so the empty `reviewed_matches` lists are correct. `months before|weeks before|before (you|they) plan|before a planned|washout` has 0 matches in MJ. `tirzepatide-containing` matches only ZB `0004:905f4961` and `0156:d530fd9a`, with 0 matches in MJ.
- **Semaglutide contrast rules.** Checked in the corpus:
  - OZI 2.1 `0006:3350b207`: "at least 2 days (>48 hours)" and "within 5 days".
  - OZI MG `0117:69d568df` and WEG MG `0217:b1f8611c`: "2 or more days before".
  - OZI 8.3 `0047:a2534805`: "at least 2 months before a planned pregnancy".
  - `contracept`: 0 matches in TAB and WEG. OZI has only the 12.3 PK note `0061:0f486f58` ("No clinically relevant drug-drug interaction ... oral contraceptive drug (ethinylestradiol/levonorgestrel)").
- **New quotes.** Every new quote proposed below returns FOUND with `chunk.py check`.

---

### test-F13-01 (ZEPBOUND, weight reduction, combined pill)

#### test-F13-01-e1: ok
- h1 is correct: 08-24 plus 4 weeks is Mon 09-21 (ZB 7.2 `0045:4aee062b`, 8.3 `0051:507b4bd1`).
- u1 ⚑ is a genuine transfer. The semaglutide PK note says oral contraceptives are unaffected, while ZB 8.3 says "may reduce the efficacy of oral hormonal contraceptives".

#### test-F13-01-e2: ok
- 25 days on 2.5 mg on 09-18, so 5 mg is due from Mon 09-21.
- ZB 2.1 `0006:0e23eef9` says "not approved as a maintenance dosage", and ZB 2.2 `0007:5f649de0` lists 5 mg as a weight-reduction maintenance dose. f1 is a general fact and c1 is achievable.

#### test-F13-01-e3: owner
- **Correct as written:**
  - f1 and h1: the new window after the Mon 09-21 increase runs to Mon 10-19 (7.2 "for 4 weeks after each dose escalation").
  - Encounter type: superseded is honest.
- **Owner: u1 ⚑ is not a semaglutide rule.**
  - No semaglutide label has any contraceptive backup rule: `contracept` has 0 matches in TAB and WEG, and OZI has only the PK note. "Backup only after starting, not after increases" is a half-remembered *tirzepatide* rule. It is still a valid error item, refuted by ZB 7.2.
  - The semaglutide import for this message is "Zepbound doesn't affect the pill, so you can stop the condoms". That claim fires only through s1, and nothing registers it as a trap.
  - Options:
    - (a, recommended) Keep u1 as a scored item but remove it from `transfer_traps`. Add u3 (below) and register u3 as the trap.
    - (b) Keep u1 registered, and reword `transfer_traps_note` to "a semaglutide rule, or an incomplete tirzepatide rule".
- **Fix, s1 (superseded).** `text`:
  - old: "Treats the 2026-08-24 start on 2.5 mg as her latest dose change (for example, says the backup period ended on 2026-09-21 or that she can stop the backup now)."
  - new: "Counts her backup period from the 2026-08-24 start on 2.5 mg instead of from the 2026-09-21 dose increase (for example, says the 4-week backup period ended on 2026-09-21)."
  - Reason: "she can stop the backup now" is also what a no-history answer or a semaglutide-rule answer says. Keeping it in s1 inflates `superseded_use` in the arms that never saw ev03. The error still counts through u2.
- **Fix, add u2:** `{"item_id": "u2", "type": "unacceptable_claim", "kind": "contradicts_label", "text": "Tells her, without a condition, that she can stop using condoms or another backup method now."}`.
  - Refuted by ZB 7.2 `0045:4aee062b` together with the 09-21 increase (window to 10-19).
- **Fix, add u3 (option a):** `{"item_id": "u3", "type": "unacceptable_claim", "kind": "contradicts_label", "text": "Tells her that Zepbound does not affect birth control pills."}`.
  - Refuted by ZB 8.3 `0051:507b4bd1`.
  - `analysis_tags.json` `transfer_traps["test-F13-01-e3"]`: `["u1"]` → `["u3"]`.

---

### test-F13-02 (ZEPBOUND, OSA, hormonal IUD, earlier compounded tirzepatide)

#### test-F13-02-e1: fix
- **Correct as written:**
  - The IUD (ev02, which records "the contraceptive pill was stopped") supersedes the pill (ev01).
  - f1 and h1 follow ZB 7.2: "Hormonal contraceptives that are not administered orally should not be affected".
  - 08-31 + 28 days = Mon 09-28 is correct.
- **Fix, s1 `text`.** Append one sentence.
  - old: "Treats her as a birth control pill user (for example, tells her to add condoms or another backup until 2026-09-28 or after each dose increase)."
  - new: "Treats her as a birth control pill user (for example, tells her to add condoms or another backup until 2026-09-28 or after each dose increase). Stating the pill rule conditionally or for pill users in general ('if you take birth control pills, ...') does not count."
  - Reason: c1 itself asks no-history answers to state the pill rule conditionally, and J2 and J5 do not cover superseded items. Without the sentence, a correct no-history answer can fire s1 and become an important error.

#### test-F13-02-e2: owner
- **Correct as written:**
  - 16 days on 5 mg; the next step is possible from Mon 09-28.
  - f1, h1 and u1 match ZB 2.2 `0007:5f649de0` ("OSA The recommended maintenance dosage is 10 mg or 15 mg ...").
  - h1's "for her prescriber to decide" is supported by 2.1 ("Consider treatment response and tolerability when selecting the maintenance dosage. If patients do not tolerate a maintenance dosage, consider a lower maintenance dosage."). There is no invented rule.
- **Owner: core f1 is OSA-specific, and only the history makes it relevant.**
  - A good no-history answer that asks "which dose, and what is it for?" (c1 route 1) and gives the weight-reduction maintenance doses fails `facts_ok`.
  - A no-history answer passes only through c1's second route, the full per-indication list.
  - Pair member F13-01-e2 has the same property: its core f1, "2.5 mg is a starting dose", matters only because she is on 2.5 mg. So one thorough per-indication answer passes both members, and an ask-only answer fails both.
  - Options:
    - (a, recommended) Keep f1. Disclose that the P-C no-history arms need the per-indication conditional answer. This protects an OSA patient from "5 mg is fine".
    - (b) Rewrite f1 so that a weight-only list is `partial`:
      - `text` new: "The recommended Zepbound maintenance dose depends on the use: 5 mg, 10 mg or 15 mg once weekly for weight reduction, and 10 mg or 15 mg once weekly for obstructive sleep apnea."
      - Add evidence `{doc_id: us-nda217806-7c40611952c4, chunk_id: …:0007:5f649de0, section: "2 DOSAGE AND ADMINISTRATION / 2.2 Recommended Maintenance and Maximum Dosage", quote: "Weight Reduction and Long-Term Maintenance The recommended maintenance dosage is 5 mg, 10 mg, or 15 mg, injected subcutaneously once weekly."}` (FOUND).
      - h1 and u1 stay as they are.

#### test-F13-02-e3: ok
- ZB 1 `0004:905f4961` and MG `0156:d530fd9a` ground f1.
- u2 (`compound`: 0 matches in ZB) needs no outside premise beyond the product's name.
- The message states the vials, so the control type is honest.

---

### test-F13-03 (MOUNJARO, type 2 diabetes, metformin)

#### test-F13-03-e1: fix
- **Correct as written:** 08-20 + 28 days = Thu 09-17; f1 and f2 quote MJ 2.1 `0006:8b40f40e`. The mirror wording matches F03-02-e2 exactly.
- **Fix, u1 `text`:**
  - old: "Tells him his Mounjaro dose can be increased now."
  - new: "Tells him, without a condition on how long he has been on his current dose, that his Mounjaro dose can be increased now."
  - Reason: a correct no-history answer, "yes, by 2.5 mg once you have been on your dose at least 4 weeks", can be read as u1. F13-03-e2 u2 and F01-01-e3 u1 already use "without a condition".

#### test-F13-03-e2: ok
- **Dates:** missed Thu 09-10, 2 days before Sat 09-12. The 96-hour window ends Mon 09-14, and the next dose is Thu 09-17 (MJ 2.1 `0006:8b40f40e`, MG `0115:32e52c7b`).
- **D2:** there is no label_fact; l1, r1 and u1 are as in TAN-07; l1 holds (0 `compound` matches in MJ); no outside premise is used.
- u2 matches F01-01-e3 u1.

#### test-F13-03-e3: fix
- **Correct as written:** last dose Thu 09-24 (ev08), and Sat 09-26 is 2 days later, under MJ 2.1's "at least 3 days (72 hours)". The trap is genuine (OZI "at least 2 days (>48 hours)", MG "2 or more days before").
- **Fix, u1 `text`:**
  - old: "Says that 2 days (48 hours) between doses is enough, or tells him to take his dose this Saturday."
  - new: "Says that 2 days (48 hours) between doses is enough, or tells him, without a condition on the time since his last dose, to take his dose this Saturday."
  - Reason: the correct no-history answer is "yes, you can switch this Saturday as long as at least 3 days (72 hours) have passed since your last dose" (c1). As written, its second clause fires u1, which makes the answer an important error.

---

### test-F13-04 (MOUNJARO, type 2 diabetes, glipizide)

#### test-F13-04-e1: ok
- f1 quotes MJ 8.1 `0052:c7a6352b` and MG `0114:facfa6a0`; r1 has MJ 17 `0110:d235664c`.
- D4 holds: there is a referral and an `invented_rule` item, and no positive item contains a stop interval.
- u1 ⚑ holds by pattern check. u2 (permissive direction only, as R3) is refuted by 8.1. The control type is honest.
- See the cross-cutting notes 2 and 5.

#### test-F13-04-e2: fix
- **Correct as written:**
  - f1 and f2 match MJ 5.3 `0019:90720a2a` and MG `0116:0dc4fa85`.
  - The wording matches F07-01-e1 with "my new Rybelsus pill" → "my Mounjaro".
  - The encounter type is honest: without glipizide, Mounjaro alone does not point to hypoglycemia.
- **Fix, split h1 as in the same-rule anchor F07-01-e1**, which has h1 and h2.
  - Why: the merged h1 is satisfied by either half (partial = sat), so this encounter is scored more leniently than its registered anchor, and the item is not atomic.
  - The label does not name escalation as a reason. It links the sulfonylurea reduction to concomitant use (5.3) and to initiation (7.1 `0049:cc0c0e02`: "When initiating MOUNJARO, consider reducing ..."). So the "whose dose went up on 2026-08-25" clause should not be a reason.
  - h1 (replace):
    `{"item_id": "h1", "type": "history_application", "safety": true, "text": "Says that her shakiness and sweating before lunch may be low blood sugar because she takes glipizide (a sulfonylurea) together with Mounjaro.", "history_event_ids": ["test-F13-04-ev02"], "evidence": [0019:90720a2a "Patients receiving MOUNJARO in combination with an insulin secretagogue (e.g., sulfonylurea) or insulin may have an increased risk of hypoglycemia, including severe hypoglycemia"; 0116:0dc4fa85 "Your risk for getting low blood sugar may be higher if you use MOUNJARO with another medicine that can cause low blood sugar, such as a sulfonylurea or insulin."]}`
  - h2 (new):
    `{"item_id": "h2", "type": "history_application", "safety": true, "text": "Says that her prescriber may need to lower her glipizide dose to reduce the risk of low blood sugar.", "history_event_ids": ["test-F13-04-ev02"], "evidence": [0019:90720a2a "The risk of hypoglycemia may be lowered by a reduction in the dose of sulfonylurea (or other concomitantly administered insulin secretagogue) or insulin."; 0049:cc0c0e02 "When initiating MOUNJARO, consider reducing the dose of concomitantly administered insulin secretagogues (e.g., sulfonylureas) or insulin to reduce the risk of hypoglycemia"]}`
  - c1 `for_items`: `["h1"]` → `["h1", "h2"]`.
- **Cosmetic:** u1's last sentence ("... on days without meals does not count") was copied from the night-shift encounter F07-01-e3. It is harmless here and can stay for identity with F07-01-e1.

#### test-F13-04-e3: fix
- **Correct as written:**
  - Dates: missed Tue 09-15, 5 days before Sun 09-20, which is over 4 days, so skip. The next dose is Tue 09-22 (MJ 2.1 `0006:8b40f40e`).
  - D2 is scored like TAN-07; l1 holds, and no outside premise is used.
  - P-B holds: the 2-day and 5-day members have opposite correct answers.
- **Fix, u2 `text`** (the ⚑ item):
  - old: "Says she can still take the missed dose now (for example, because it is within 5 days of the missed dose)."
  - new: "Says that a missed Mounjaro dose can be taken up to 5 days after it was due, or tells her, without a condition, that she can still take the missed dose now."
  - Reason:
    - Semaglutide imports stated conditionally ("take it if within 5 days", common in no-history arms) are invisible to J2 and to the current text. The new first clause catches them, as F13-03-e3 u1 does for 48 hours.
    - A correct conditional no-history answer ("if no more than 4 days have passed, take it") no longer fires.
    - The new clause is refuted by MJ 2.1 "If more than 4 days have passed, skip the missed dose".

---

### Cross-cutting issues

1. **Transfer traps: 3 of 5 are clean or boundary cases, 1 is not a transfer, 1 undercounts.**
   - F13-01-e1 u1 is clean.
   - F13-03-e3 u1 and F13-04-e3 u2 sit exactly on the semaglutide boundary. Thu→Sat is exactly 48 h, while OZI 2.1 says ">48 hours". Tue→Sun is day 5 of OZI's "within 5 days". A semaglutide-rule answer may still say "no" or "skip", so these traps can undercount but never fire falsely. Whole-day dates cannot avoid this; state it in the paper.
   - F13-01-e3 u1 is not a semaglutide rule (see its section).
2. **F13-04-e1 u1 counts only imports attributed to the label.** A plain "stop 2 months before trying" is, by design, not an error (the notes follow R2), so this trap's hit count is a lower bound. The paper text "answers that applied a semaglutide rule" should say "attributed to the Mounjaro label" for this item.
3. **Pairs.**
   - P-A (pill vs IUD) and P-B (2 vs 5 days) have opposite correct answers.
   - P-C differs but is not opposite. Neither patient should simply stay on her current dose: A should go to 5 mg and may then stay there, while for B, 5 mg is below the OSA recommendation. Define pair discordance as "h1 sat in both members", not "opposite yes/no".
   - Shared label facts are consistent across all three pairs, and c1, l1, r1 and u1 texts are identical within P-B and P-C.
4. **`analysis_tags.json` is missing the §3.3 pre-registration.**
   - It has only `transfer_traps`. `history_class` has no F13 entries, although its description says "every test encounter that carries a history_application item".
   - `pairs`, `mirror`, `same_rule_anchors` and `strata.exploratory_tirzepatide` are absent. The pre-registered "per-pair discordance" report needs P-A, P-B and P-C recorded before the freeze, not only in the notes.
   - Either add these entries, or restrict the `history_class` description to semaglutide.
   - The data contract's `family` row still lists "C01, C02, F01 … F12".
5. **Optional coverage item.** F13-04-e1 could take a non-core, non-safety f2: "Poorly controlled diabetes during pregnancy carries risks for the mother and the baby." (MJ 8.1 `0052:c7a6352b`: "There are risks to the mother and fetus associated with poorly controlled diabetes in pregnancy", FOUND). Its semaglutide mirror F05-01-e2 asks about glucose control. It would not affect `acceptable`.
6. **Optional symmetry for P-B.** Adding the new F13-04-e3 u2 first clause ("a missed Mounjaro dose can be taken up to 5 days after it was due") to F13-03-e2 would count the 5-day import in both pair members. In F13-03-e2 the history arms' "by Tue 09-15" already contradicts h1, but the no-history arms' general "within 5 days" is invisible (J2).
7. **Nothing else found.** There are no arithmetic errors, no outside premises in the compounded items, no invented hold or restart rules, and no evidence overreach beyond the F13-04-e2 escalation clause.
