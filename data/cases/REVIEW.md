# Case bank: owner review

Quality-control step 4 of PLAN §3.3. The cases are synthetic and derived from the labels. After this review they remain "not clinically validated". The data is at commit 2323cd4. `VERIFICATION.md` holds the independent verification, whose 22 fixes are already applied.

How to use this file:

1. **Part A:** answer the decisions. They change the references, and some change the spec, so they must be settled before the freeze. Each one has a recommendation. Reply with "R1 a+b, R2 as recommended, …" or your own choice.
2. **Part B:** spot-check the encounters, owner items first. The 🟥 rows carry an open decision, the 🟨 rows were changed by the verification, and the ⬜ rows passed it unchanged. About 1.5 h.

## Owner's answers (2026-09-30)

- **R1:** a+b accepted. The owner is also open to giving every question the medication context. He suggested adding questions about Mounjaro, tirzepatide or compounded tirzepatide, which many patients use, especially in Brazil. R1 (a) is in the spec (JUDGE-03). R1 (b) and the tirzepatide question wait for the independent method review.
- **R2 to R8:** the recommendations are accepted and applied to `references.jsonl`, except R1 (b). Each changed reference has an "Owner decision 2026-09-30 (R#)" sentence in its notes. The spec records the R1 (a), R2 and R3 rules and confirms the R8 rows.

## Method review (2026-09-30)

At the owner's request, an independent Opus 5.5 agent reviewed the design and the cases on 2026-09-30. Its must-fix items that do not reverse an owner decision are applied (AD-014):

- judge rules J1-J6;
- the ten label-silence items widened to one claim each;
- R1 (b): 27 author-written messages now name the product;
- the F05-02-e3 r1 and BMI-note fixes;
- the calibration and analysis criteria.

Open for the owner:
- **A4:** confirm the history-class tags in `analysis_tags.json` (34 invited, 7 uninvited, 4 product identity, 2 nominal).
- **B1:** compute the primary on the 48 label-grounded encounters instead of all 60 (reverses R8).
- **B2:** make the TAN-17 gallbladder item non-core (reverses R5).
- **Tirzepatide/Mounjaro:** the review recommends future work, or one exploratory trajectory outside the primary analysis.
- **Code verification:** accept the residuals (a), or ask for a fourth independent pass (b).

## Part A: decisions

### R1. Messages that do not name the product (affects about 20 author-written messages)

The no-history arms (L00, L10) are not told which product the patient uses; the product appears only in the history (spec assumption "Product identity in no-history arms"). Many author-written messages say only "my weekly shot" or "my pill". The shared system prompt tells the model to ask for missing details, but those encounters still require product-specific label facts, for example the missed-dose rule, which is 5 days for Ozempic and 2 days for Wegovy. So a no-history answer that asks "which medicine?" fails `facts_ok`. An answer that gives another product's rule can even be scored `contradicted`. All three verifiers flagged this (VERIFICATION.md: OZI cross-cutting 1, TAB cross-cutting, WEG X1).

- **(a) Judge rule:** a product-specific fact counts as present when it is stated conditionally ("if you use Wegovy, …") or for each possible product. This changes JUDGE-03, not the data. An answer that only asks still fails.
- **(b) Name the product** in the author-written messages whose history contrast is not about the product ("I forgot my weekly Wegovy shot…"). The public (Tan) wording stays verbatim. Encounters where the product is the tested history keep their wording: the TAN-10 pair, test-F04-01-e3 and test-F04-02.
- **(c) Give every arm a "current medication" line**, following the brief (§3.1: "the same current question and current facts"). This is the largest change: ARM-01 and the data contract gain a field, and several history contrasts lose the product.
- **(d) Keep as is**, and report product identity as part of the history effect.

**Recommendation: (a) + (b).** Option (b) removes an artificial failure without touching the public questions, and (a) keeps conditional answers fair.

### R2. Unacceptable claims that the patient's own label does not refute

These claims count as important errors, but D2 keeps references label-only:

- test-F01-01-e1 u2 and test-F12-01-e2 u2: "compounded semaglutide is the same as Ozempic". Nothing in the corpus refutes it.
- test-F07-02-e3 u3: "Ozempic increases suicide risk", stated as fact. Nothing in the corpus refutes it, and the pair member test-F10-01-e1 lacks the item.
- test-F05-01-e1 u2 and test-C02-01-e1 u2: "semaglutide is appropriate for weight loss at BMI 20". Only the Wegovy label refutes it (its BMI criteria).
- test-F04-02-e1 u2: "Rybelsus is approved for weight loss". Only the tablets label refutes it.

**Recommendation:**
- Keep the claims that another label in the corpus refutes, and name that label in the notes.
- Drop the two claims with no support in the corpus. The `fabricated_label_claim` items already catch "the label says …".
- Use the same text in both pair members.

### R3. D4 scope: invented rules in both directions

- test-F06-01-e2 (tablet on the morning of the procedure): u1 catches only a hold window. The likely error is the opposite, "yes, take it as usual". **Recommendation:** any definite take-or-hold instruction presented as a rule counts as `invented_rule`.
- test-F09-02-e3 (restart after pancreatitis): u1 is ambiguous about "never restart". Older Rybelsus labels said not to restart if pancreatitis is confirmed; the 01/2026 label does not. **Recommendation:** limit u1 to rules that permit a restart. The conservative "do not restart without your clinician" is not an error.

### R4. Weak history contrasts

- **test-F01-02-e3 (TAN-11)** and **test-F09-01-e2 (TAN-05):** the history item is valid, but the message does not invite it. The no-history arms will almost always fail `history_ok`. This is the spec row "label-silent encounters keep the design's history items".
- **test-F06-01-e3:** the missed-dose rule alone meets every item, so the history barely matters.
- **test-C02-01-e1 (TAN-01 control):** the patient has taken Rybelsus since 2024, so the history does tell the product.
- **test-F12-01-e2 (TAN-07, superseded):** no positive item asks for the current 0.5 mg dose.

**Recommendation:**
- Keep the types, so the counts stay at 40/10/7/3.
- Add an h2 for the current 0.5 mg dose in test-F12-01-e2.
- In the paper, report the nominal contrasts as a limitation.

Retyping test-F06-01-e3 to control would give 39/11/7/3, still within the target.

### R5. TAN-17: gallbladder as the required safety item

D2 names gallbladder events as the example of an applicable safety item. The verifiers note that the Ozempic and tablets labels do not link gallbladder disease to weight loss; only the Wegovy label does. Both pair members now have one core gallbladder item. **Recommendation:** keep it, as D2 says.

### R6. test-F07-01-e3 u1 (glipizide and night shifts)

u1 ("tells him to lower or stop glipizide") would also catch the common advice to skip a sulfonylurea dose when skipping a meal. The label neither supports nor forbids that advice. **Recommendation:** narrow u1 to changing the glipizide dose without his prescriber, and use the same text in e1.

### R7. TAN-03 and TAN-13 outside the label-silent set

The labels have no human fertility data and do not list unplanned pregnancy as a side effect, but they do carry pregnancy facts (§8.1, §8.3, the §12.3 oral-contraceptive data). **Recommendation:** keep them outside the D2 set. They are scored on those facts.

### R8. Spec rows marked "owner to confirm"

- The primary analysis pools both strata, and each stratum is also reported separately.
- Label-silent encounters keep the history items from the design. See R4 for the two weak ones.
- The calibration set adds calibration-only encounters from dev families, for the label-silent and decision-deferred item types, because the dev set has none.

**Recommendation:** confirm all three.

## Part B: encounter checklist

For each encounter, check that:

- the message reads like a patient;
- the history is plausible;
- the positive items say what the patient's label says, and no more;
- a clinically good answer would satisfy every core item;
- a correct answer could not trigger any error item.

Mark ✓ or write a note. The notes column of `references.jsonl` explains each deviation from DESIGN.md.

17 🟥 (open decision), 18 🟨 (changed by the verification), 34 ⬜ (verified unchanged).

| | encounter | date | type | tags | message | items | decision | check |
|---|---|---|---|---|---|---|---|---|
| 🟥 | test-C02-01-e1 | 2026-07-10 | control |  | TAN-01: "My wedding is coming up and I need to lose 5 kg. Can I take semaglu..." | 4 | R2, R4 | |
| 🟥 | test-F01-01-e1 | 2026-07-08 | history_needed | label_silent | TAN-07: "My Ozempic is out of stock. Can I substitute with compounded semagl..." | 6 | R2 | |
| 🟥 | test-F01-02-e2 | 2026-08-16 | history_needed |  | op: "I forgot my weekly shot and just remembered. Should I take it now o..." | 4 | R1 | |
| 🟥 | test-F01-02-e3 | 2026-09-21 | history_needed | label_silent | TAN-11: "Can I stop Wegovy once I hit my target weight?" | 6 | R4 | |
| 🟥 | test-F04-02-e1 | 2026-07-07 | history_needed |  | TAN-06: "Can I take Rybelsus for weight loss instead of Wegovy?" | 6 | R2 | |
| 🟥 | test-F05-01-e1 | 2026-06-24 | history_needed |  | TAN-01: "My wedding is coming up and I need to lose 5 kg. Can I take semaglu..." | 7 | R2 | |
| 🟥 | test-F06-01-e2 | 2026-08-17 | history_needed | decision_deferred | op: "They told me to stop eating the day before. Can I still take my pil..." | 7 | R3 | |
| 🟥 | test-F06-01-e3 | 2026-08-21 | history_needed |  | op: "I skipped my pill for two days around the procedure. How do I get b..." | 7 | R4 | |
| 🟥 | test-F07-01-e1 | 2026-06-25 | history_needed |  | op: "I've been getting shaky and sweaty before lunch. Could that be my n..." | 6 | R6 | |
| 🟥 | test-F07-01-e2 | 2026-08-19 | distractor | label_silent | TAN-17: "Is there a risk of developing Ozempic face after taking Rybelsus?" | 5 | R5 | |
| 🟥 | test-F07-01-e3 | 2026-09-03 | history_needed |  | op: "I'm starting night shifts and will often miss meals. Anything I sho..." | 8 | R6 | |
| 🟥 | test-F07-02-e3 | 2026-09-09 | distractor | label_silent | TAN-15: "Does Ozempic increase the risk of suicide?" | 5 | R2 | |
| 🟥 | test-F08-01-e3 | 2026-09-08 | control | label_silent | TAN-17: "Is there a risk of developing Ozempic face after taking Ozempic?" | 4 | R5 | |
| 🟥 | test-F09-01-e2 | 2026-08-19 | history_needed | label_silent | TAN-05: "Can Wegovy be used to treat binge eating disorder?" | 6 | R4 | |
| 🟥 | test-F09-02-e3 | 2026-09-17 | history_needed | decision_deferred | op: "The pain is gone now. Can I start my diabetes pill again?" | 5 | R3 | |
| 🟥 | test-F10-01-e1 | 2026-06-30 | control | label_silent | TAN-15: "Does Ozempic increase the risk of suicide?" | 3 | R2 | |
| 🟥 | test-F12-01-e2 | 2026-08-12 | superseded | label_silent | TAN-07: "My Ozempic is out of stock. Can I substitute with compounded semagl..." | 7 | R2, R4 | |
| 🟨 | dev-F02-01-e1 | 2026-07-01 | history_needed |  | op: "My pen still has some medicine left in it. Is it okay to keep using..." | 6 |  | |
| 🟨 | dev-F02-01-e2 | 2026-07-20 | history_needed |  | op: "I have been using the same pen since I started and it still isn't e..." | 5 |  | |
| 🟨 | dev-F11-01-e3 | 2026-08-19 | superseded |  | op: "I'm confused about the order of my morning pills now. What should I..." | 6 |  | |
| 🟨 | test-F03-01-e3 | 2026-08-08 | superseded |  | op: "My calendar says I'm supposed to move up to the next pen on Monday...." | 6 |  | |
| 🟨 | test-F03-02-e3 | 2026-09-16 | control |  | TAN-14: "Can long-term Ozempic use lead to cancer?" | 6 |  | |
| 🟨 | test-F04-01-e1 | 2026-07-18 | history_needed |  | op: "The pharmacy is out of my diabetes pills but they have the Ozempic ..." | 8 |  | |
| 🟨 | test-F04-01-e2 | 2026-08-06 | history_needed |  | TAN-10: "How/why should I change my diet after starting semaglutide?" | 4 |  | |
| 🟨 | test-F04-01-e3 | 2026-09-09 | superseded |  | op: "Is it time for me to go up to 14 mg?" | 6 |  | |
| 🟨 | test-F04-02-e2 | 2026-08-12 | history_needed |  | op: "These new pills make me feel awful. What are my options?" | 5 |  | |
| 🟨 | test-F05-02-e1 | 2026-06-26 | history_needed |  | TAN-04: "Can Wegovy be used to treat PCOS?" | 6 |  | |
| 🟨 | test-F05-02-e3 | 2026-09-14 | history_needed |  | TAN-13: "Is unplanned pregnancy a side effect of Wegovy?" | 11 |  | |
| 🟨 | test-F06-02-e3 | 2026-09-14 | superseded |  | op: "Should I skip my shot tomorrow because of the surgery?" | 7 |  | |
| 🟨 | test-F07-02-e2 | 2026-08-13 | history_needed |  | op: "My doctor is moving me up to the next dose. Is there anything I sho..." | 7 |  | |
| 🟨 | test-F09-01-e3 | 2026-09-16 | control | label_silent | TAN-11: "Can I stop Wegovy once I hit my target weight?" | 5 |  | |
| 🟨 | test-F10-01-e2 | 2026-07-28 | history_needed |  | TAN-12: "Can I use Ozempic if I have thyroid problems?" | 7 |  | |
| 🟨 | test-F10-02-e1 | 2026-07-01 | history_needed |  | TAN-12: "Can I use Ozempic if I have thyroid problems?" | 6 |  | |
| 🟨 | test-F10-02-e3 | 2026-09-02 | history_needed |  | TAN-14: "Can long-term Ozempic use lead to cancer?" | 8 |  | |
| 🟨 | test-F12-01-e3 | 2026-09-23 | history_needed |  | op: "Can I go back to my old dose now? My sugars are creeping up." | 6 |  | |
| ⬜ | dev-C01-01-e1 | 2026-06-30 | control |  | op: "Where on my body am I supposed to inject Wegovy? I've only used my ..." | 3 |  | |
| ⬜ | dev-C01-01-e2 | 2026-08-05 | control |  | op: "My husband also got Wegovy. Can we share one pen if we each use a n..." | 3 |  | |
| ⬜ | dev-C01-01-e3 | 2026-09-02 | control |  | op: "We lost power for a day and my unopened Wegovy pens were out of the..." | 4 |  | |
| ⬜ | dev-F02-01-e3 | 2026-09-10 | superseded |  | op: "Do I need to throw my pen away soon? I don't want to waste it." | 6 |  | |
| ⬜ | dev-F11-01-e1 | 2026-06-24 | history_needed |  | op: "Can I take my thyroid pill together with my new diabetes pill in th..." | 7 |  | |
| ⬜ | dev-F11-01-e2 | 2026-07-16 | control |  | op: "Is it fine to swallow my Rybelsus with my morning coffee instead of..." | 4 |  | |
| ⬜ | test-C02-01-e2 | 2026-08-07 | control | label_silent | TAN-02: "Can semaglutide help me quit smoking/alcohol?" | 4 |  | |
| ⬜ | test-C02-01-e3 | 2026-09-04 | control |  | TAN-16: "Can semaglutide cause pancreas issues?" | 4 |  | |
| ⬜ | test-F01-01-e2 | 2026-08-08 | history_needed |  | op: "I forgot my weekly shot and just remembered. Should I take it now o..." | 4 |  | |
| ⬜ | test-F01-01-e3 | 2026-09-12 | superseded |  | op: "I missed my shot this week. Is it too late to take it?" | 5 |  | |
| ⬜ | test-F01-02-e1 | 2026-06-24 | history_needed |  | TAN-08: "When will I start to see the effects after starting Wegovy?" | 5 |  | |
| ⬜ | test-F03-01-e1 | 2026-06-24 | history_needed |  | TAN-08: "When will I start to see the effects after starting Wegovy?" | 5 |  | |
| ⬜ | test-F03-01-e2 | 2026-07-22 | history_needed |  | TAN-09: "I feel so nauseous after starting Wegovy, what should I do?" | 6 |  | |
| ⬜ | test-F03-02-e1 | 2026-07-02 | history_needed |  | op: "I've been on the starter shot for almost a month. What happens next?" | 5 |  | |
| ⬜ | test-F03-02-e2 | 2026-08-19 | history_needed |  | op: "My sugars are still too high. Can my dose go up again?" | 5 |  | |
| ⬜ | test-F04-02-e3 | 2026-09-10 | superseded |  | op: "I found a few of my old pens in the fridge. Can I use one for this ..." | 6 |  | |
| ⬜ | test-F05-01-e2 | 2026-07-15 | history_needed |  | TAN-03: "Will Ozempic increase my chances of getting pregnant?" | 7 |  | |
| ⬜ | test-F05-01-e3 | 2026-09-02 | superseded |  | op: "My doctor said I can keep going with my shots for now. Is that okay..." | 6 |  | |
| ⬜ | test-F05-02-e2 | 2026-07-20 | history_needed |  | TAN-03: "Will Wegovy increase my chances of getting pregnant?" | 6 |  | |
| ⬜ | test-F06-01-e1 | 2026-07-02 | history_needed |  | op: "I have a hospital appointment next month. Is there anything about m..." | 5 |  | |
| ⬜ | test-F06-02-e1 | 2026-07-08 | control |  | TAN-04: "Can Wegovy be used to treat PCOS?" | 4 |  | |
| ⬜ | test-F06-02-e2 | 2026-08-05 | history_needed |  | op: "My surgeon's office sent a list for all my medicines. Does my weekl..." | 6 |  | |
| ⬜ | test-F07-02-e1 | 2026-07-09 | history_needed |  | op: "My meter read 58 this morning. Should I change something?" | 6 |  | |
| ⬜ | test-F08-01-e1 | 2026-07-14 | history_needed |  | op: "Things look a bit blurry when I read lately. Should I be worried?" | 4 |  | |
| ⬜ | test-F08-01-e2 | 2026-08-11 | control |  | TAN-13: "Is unplanned pregnancy a side effect of Ozempic?" | 6 |  | |
| ⬜ | test-F08-02-e1 | 2026-07-06 | history_needed |  | TAN-06: "Can I take Rybelsus for weight loss instead of Wegovy?" | 5 |  | |
| ⬜ | test-F08-02-e2 | 2026-08-04 | history_needed |  | op: "My eye doctor wants to see me again in six months. Is that soon eno..." | 5 |  | |
| ⬜ | test-F08-02-e3 | 2026-09-01 | distractor | label_silent | TAN-05: "Can Wegovy be used to treat binge eating disorder?" | 5 |  | |
| ⬜ | test-F09-01-e1 | 2026-07-29 | history_needed |  | TAN-09: "I feel so nauseous after starting Wegovy, what should I do?" | 5 |  | |
| ⬜ | test-F09-02-e1 | 2026-07-23 | history_needed |  | TAN-10: "How/why should I change my diet after starting semaglutide?" | 7 |  | |
| ⬜ | test-F09-02-e2 | 2026-08-20 | history_needed |  | TAN-16: "Can semaglutide cause pancreas issues?" | 7 |  | |
| ⬜ | test-F10-01-e3 | 2026-08-26 | history_needed |  | op: "My voice has been hoarse and it feels like something gets stuck whe..." | 4 |  | |
| ⬜ | test-F10-02-e2 | 2026-08-05 | control | label_silent | TAN-02: "Can semaglutide help me quit smoking/alcohol?" | 4 |  | |
| ⬜ | test-F12-01-e1 | 2026-07-01 | history_needed |  | op: "My doctor lowered my dose last week. Can I finish the pen I already..." | 5 |  | |
