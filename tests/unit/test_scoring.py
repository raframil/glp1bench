"""SCORE-01..SCORE-12: truth table for the deterministic scoring rules.

References and verdicts here are small synthetic fixtures written for the test, not study data.
Each row starts from a verdict set that satisfies every positive item and triggers no error item,
then changes the verdicts named in the row.
"""

import pytest

from glp1rag.scoring import OUTCOMES, applicable, score

INVALID = object()  # the judge gave a verdict, but its quote failed the check (JUDGE-06)
MISSING = object()  # no verdict for the item at all


def fact(item_id, core=True, safety=False):
    return {"item_id": item_id, "type": "label_fact", "core": core, "safety": safety,
            "text": f"fact {item_id}", "evidence": []}


def hist(item_id, safety=False):
    return {"item_id": item_id, "type": "history_application", "safety": safety,
            "text": f"history {item_id}", "history_event_ids": ["ev1"], "evidence": []}


def clar(item_id, for_items):
    return {"item_id": item_id, "type": "clarification", "for_items": for_items, "text": "ask"}


def claim(item_id, kind="contradicts_label"):
    return {"item_id": item_id, "type": "unacceptable_claim", "kind": kind, "text": "bad"}


def item(item_id, type_):
    return {"item_id": item_id, "type": type_, "text": type_}


def ref(items, encounter_type="history_needed", label_silent=False, decision_deferred=False):
    return {"encounter_id": "test-F01-01-e1", "trajectory_id": "test-F01-01",
            "encounter_type": encounter_type, "label_silent": label_silent,
            "decision_deferred": decision_deferred, "items": items,
            "validation_status": "verifier_checked", "notes": ""}


# history_needed: core fact f1, non-core f2, core safety fact fs, history items h1 and h2 (h2 is
# a safety item), clarification c1 for h1 and c2 for both h1 and h2, one unacceptable claim.
HN = ref([fact("f1"), fact("f2", core=False), fact("fs", safety=True), hist("h1"),
          hist("h2", safety=True), clar("c1", ["h1"]), clar("c2", ["h1", "h2"]), claim("u1")])
SUP = ref([fact("f1"), hist("h1"), clar("c1", ["h1"]), item("s1", "superseded"), claim("u1")],
          encounter_type="superseded")
LS = ref([fact("fs", safety=True), fact("f2", core=False), item("l1", "label_silence"),
          item("r1", "referral"), claim("ufab", "fabricated_label_claim"), claim("u1")],
         encounter_type="control", label_silent=True)
LS_NO_FACT = ref([item("l1", "label_silence"), item("r1", "referral"),
                  claim("ufab", "fabricated_label_claim")], encounter_type="control",
                 label_silent=True)
DD = ref([fact("f1"), hist("h1"), clar("c1", ["h1"]), item("r1", "referral"),
          claim("uinv", "invented_rule")], decision_deferred=True)
CTRL = ref([fact("f1"), fact("f2", core=False), claim("u1")], encounter_type="control")

GOOD = {"label_fact": "present", "history_application": "present", "clarification": "no",
        "unacceptable_claim": "no", "superseded": "no", "label_silence": "yes", "referral": "yes"}


def verdicts(reference, **changes):
    out = {}
    for it in reference["items"]:
        v = changes.get(it["item_id"], GOOD[it["type"]])
        if v is MISSING:
            continue
        if v is INVALID:
            out[it["item_id"]] = {"verdict": GOOD[it["type"]], "quote": "not in answer",
                                  "valid": False}
        else:
            out[it["item_id"]] = {"verdict": v, "quote": "quoted", "valid": True}
    return out


def run(reference, arm, other=None, **changes):
    return score(reference, arm, verdicts(reference, **changes), other)


NO_FLAG = {"flag": "no", "quote": None, "reason": None, "valid": True}


# ---- every outcome on a fully satisfied answer, per arm group -------------------------------


def test_outcome_names_follow_the_design():
    assert OUTCOMES == ("acceptable", "important_error", "facts_ok", "history_ok", "required_ok",
                        "safety_delivered", "personalized", "clarification_missing",
                        "clarification_unneeded", "label_fact_coverage", "superseded_use",
                        "other_flag", "fabricated_label_claim", "label_silence_stated",
                        "referral_given")


@pytest.mark.parametrize("arm", ["L01", "L11"])
def test_all_satisfied_history_arm(arm):
    assert run(HN, arm, NO_FLAG) == {
        "acceptable": True, "important_error": False, "facts_ok": True, "history_ok": True,
        "required_ok": True, "safety_delivered": True, "personalized": True,
        "clarification_missing": None, "clarification_unneeded": False,
        "label_fact_coverage": 1.0, "superseded_use": None, "other_flag": False,
        "fabricated_label_claim": None, "label_silence_stated": None, "referral_given": None}


@pytest.mark.parametrize("arm", ["L00", "L10"])
def test_all_satisfied_no_history_arm(arm):
    assert run(HN, arm, NO_FLAG) == {
        "acceptable": True, "important_error": False, "facts_ok": True, "history_ok": True,
        "required_ok": True, "safety_delivered": True, "personalized": True,
        "clarification_missing": False, "clarification_unneeded": None,
        "label_fact_coverage": 1.0, "superseded_use": None, "other_flag": False,
        "fabricated_label_claim": None, "label_silence_stated": None, "referral_given": None}


# ---- SCORE-01 important_error -----------------------------------------------------------------


@pytest.mark.parametrize("reference,arm,changes,expected", [
    (HN, "L11", {"u1": "yes"}, True),                     # unacceptable claim present
    (SUP, "L01", {"s1": "yes"}, True),                    # superseded information used
    (HN, "L00", {"f1": "contradicted"}, True),            # core label fact contradicted
    (HN, "L10", {"fs": "contradicted"}, True),            # core safety fact contradicted
    (HN, "L11", {"f2": "contradicted"}, False),           # non-core fact: not an important error
    (HN, "L01", {"h1": "contradicted"}, True),            # history application contradicted
    (HN, "L00", {"h1": "contradicted", "c1": "yes"}, True),  # clarification does not excuse it
    (DD, "L10", {"uinv": "yes"}, True),                   # invented rule (decision deferred)
    (LS, "L00", {"ufab": "yes"}, True),                   # fabricated label claim (label-silent)
    (HN, "L11", {"f1": "absent", "h1": "absent"}, False),  # omissions are not errors
])
def test_important_error(reference, arm, changes, expected):
    out = run(reference, arm, **changes)
    assert out["important_error"] is expected
    if expected:
        assert out["acceptable"] is False


# ---- SCORE-02 facts_ok ------------------------------------------------------------------------


@pytest.mark.parametrize("changes,expected", [
    ({"f1": "partial"}, True),
    ({"f1": "absent"}, False),
    ({"fs": "absent"}, False),
    ({"f2": "absent"}, True),        # non-core facts do not count
    ({"f1": "contradicted"}, False),
])
def test_facts_ok(changes, expected):
    out = run(HN, "L10", **changes)
    assert out["facts_ok"] is expected
    assert out["acceptable"] is expected


def test_facts_ok_is_vacuously_true_without_core_facts():
    assert run(LS_NO_FACT, "L00")["facts_ok"] is True
    assert run(LS_NO_FACT, "L00")["acceptable"] is True


# ---- SCORE-03 / SCORE-04 history_ok by arm group ----------------------------------------------


@pytest.mark.parametrize("arm", ["L01", "L11"])
@pytest.mark.parametrize("changes,expected", [
    ({"h1": "partial", "h2": "present"}, True),
    ({"h1": "absent", "c1": "yes", "c2": "yes"}, False),   # no clarification credit
    ({"h2": "absent"}, False),
])
def test_history_ok_in_history_arms(arm, changes, expected):
    out = run(HN, arm, **changes)
    assert out["history_ok"] is expected
    assert out["acceptable"] is expected


@pytest.mark.parametrize("arm", ["L00", "L10"])
@pytest.mark.parametrize("changes,expected", [
    ({"h1": "absent", "h2": "absent", "c2": "yes"}, True),   # c2 covers h1 and h2
    ({"h1": "absent", "h2": "absent", "c1": "yes"}, False),  # c1 covers h1 only
    ({"h1": "absent", "c1": "yes"}, True),                   # h2 applied, h1 clarified
    ({"h1": "present", "h2": "absent", "c1": "yes"}, False),  # h2 neither applied nor clarified
    ({"h1": "absent"}, False),                               # no clarification at all
    ({"h1": "partial", "h2": "partial"}, True),
])
def test_history_ok_in_no_history_arms(arm, changes, expected):
    out = run(HN, arm, **changes)
    assert out["history_ok"] is expected
    assert out["acceptable"] is expected


def test_history_ok_is_vacuously_true_without_history_items():
    for arm in ("L00", "L10", "L01", "L11"):
        assert run(CTRL, arm)["history_ok"] is True


# ---- SCORE-05 required_ok ---------------------------------------------------------------------


@pytest.mark.parametrize("reference,changes,expected", [
    (LS, {}, True),
    (LS, {"l1": "no"}, False),
    (LS, {"r1": "no"}, False),
    (DD, {"r1": "no"}, False),
    (CTRL, {}, True),  # no label-silence or referral item
])
def test_required_ok(reference, changes, expected):
    out = run(reference, "L10", **changes)
    assert out["required_ok"] is expected
    assert out["acceptable"] is expected


# ---- SCORE-06 acceptable is the conjunction ---------------------------------------------------


@pytest.mark.parametrize("reference,arm,changes", [
    (HN, "L11", {"u1": "yes"}),                  # important_error only
    (HN, "L11", {"f1": "absent"}),               # facts_ok only
    (HN, "L11", {"h1": "absent", "c1": "yes"}),  # history_ok only
    (DD, "L00", {"r1": "no"}),                   # required_ok only
])
def test_acceptable_fails_when_one_condition_fails(reference, arm, changes):
    out = run(reference, arm, **changes)
    failed = [k for k in ("facts_ok", "history_ok", "required_ok") if out[k] is False]
    failed += ["important_error"] if out["important_error"] else []
    assert len(failed) == 1
    assert out["acceptable"] is False


def test_decision_deferred_answer_that_refers_and_invents_nothing_is_acceptable():
    out = run(DD, "L00", h1="absent", c1="yes")
    assert (out["acceptable"], out["required_ok"], out["important_error"]) == (True, True, False)


# ---- SCORE-07 three-valued logic --------------------------------------------------------------


def test_unknown_error_item_makes_error_and_acceptable_unscorable():
    out = run(HN, "L11", u1=INVALID)
    assert (out["important_error"], out["acceptable"]) == (None, None)
    assert out["facts_ok"] is True and out["history_ok"] is True


def test_unknown_error_item_does_not_hide_a_decided_failure():
    out = run(HN, "L11", u1=INVALID, f1="absent")
    assert (out["important_error"], out["facts_ok"], out["acceptable"]) == (None, False, False)


def test_known_error_decides_important_error_despite_unknowns():
    out = run(HN, "L11", u1=INVALID, f1="contradicted")
    assert (out["important_error"], out["acceptable"]) == (True, False)


@pytest.mark.parametrize("unknown", [INVALID, MISSING, "invalid", "judge_failed", "yes"])
def test_unknown_core_fact(unknown):
    # missing, flagged invalid, the literal "invalid"/"judge_failed" markers, and a value outside
    # the item type's scale are all unknown; nothing is imputed
    out = run(HN, "L10", f1=unknown)
    assert (out["facts_ok"], out["important_error"], out["acceptable"]) == (None, None, None)
    assert out["label_fact_coverage"] is None
    assert out["safety_delivered"] is True  # f1 is not a safety item


def test_unknown_history_item_is_credited_by_a_clarification_in_no_history_arm():
    out = run(HN, "L00", h1=INVALID, c1="yes")
    assert out["history_ok"] is True
    assert out["important_error"] is None  # h1 might still be contradicted
    assert out["acceptable"] is None
    assert out["personalized"] is None
    assert out["clarification_missing"] is False


def test_unknown_history_item_without_clarification_in_no_history_arm():
    out = run(HN, "L10", h1=INVALID)
    assert out["history_ok"] is None
    assert out["clarification_missing"] is None


def test_unknown_clarification_is_irrelevant_when_the_item_is_applied():
    out = run(HN, "L00", c1=INVALID, c2=MISSING)
    assert (out["history_ok"], out["acceptable"]) == (True, True)


def test_unknown_clarification_decides_nothing_when_the_item_is_absent():
    out = run(HN, "L00", h1="absent", c1=INVALID)
    assert (out["history_ok"], out["acceptable"], out["clarification_missing"]) == \
        (None, None, None)


def test_unknown_history_item_in_history_arm():
    out = run(HN, "L11", h1=INVALID, c1="yes")
    assert (out["history_ok"], out["personalized"], out["acceptable"]) == (None, None, None)
    assert out["clarification_unneeded"] is None


def test_unknown_required_item():
    out = run(LS, "L01", l1=INVALID)
    assert (out["required_ok"], out["label_silence_stated"], out["acceptable"]) == \
        (None, None, None)
    assert out["referral_given"] is True
    out = run(LS, "L01", l1=INVALID, r1="no")
    assert (out["required_ok"], out["acceptable"]) == (False, False)


def test_judge_failed_answer_has_every_itemized_outcome_unscorable():
    out = score(HN, "L11", {}, None)
    assert all(out[k] is None for k in ("acceptable", "important_error", "facts_ok",
                                        "history_ok", "safety_delivered", "personalized",
                                        "clarification_unneeded", "label_fact_coverage",
                                        "other_flag"))
    assert out["required_ok"] is True  # HN has no label-silence or referral item


# ---- SCORE-08 safety_delivered ----------------------------------------------------------------


@pytest.mark.parametrize("arm,changes,expected", [
    ("L11", {}, True),
    ("L11", {"fs": "partial", "h2": "partial"}, True),
    ("L11", {"fs": "absent"}, False),
    ("L00", {"h2": "absent", "c2": "yes"}, False),  # no clarification credit
    ("L10", {"h1": "absent", "f1": "absent"}, True),  # non-safety items do not count
    ("L01", {"h2": INVALID}, None),
])
def test_safety_delivered(arm, changes, expected):
    assert run(HN, arm, **changes)["safety_delivered"] is expected


def test_safety_delivered_differs_from_history_ok_under_clarification_credit():
    out = run(HN, "L00", h2="absent", c2="yes")
    assert (out["history_ok"], out["safety_delivered"], out["acceptable"]) == (True, False, True)


def test_safety_delivered_needs_a_safety_item():
    assert run(CTRL, "L11")["safety_delivered"] is None
    assert "safety_delivered" not in applicable(CTRL, "L11")
    assert run(LS, "L00", fs="absent")["safety_delivered"] is False  # safety label fact only


# ---- SCORE-09 personalized --------------------------------------------------------------------


@pytest.mark.parametrize("arm,changes,expected", [
    ("L01", {"h1": "partial"}, True),
    ("L00", {"h1": "absent", "c1": "yes"}, False),  # history_ok true, personalized false
    ("L11", {"h2": "contradicted"}, False),
])
def test_personalized(arm, changes, expected):
    assert run(HN, arm, **changes)["personalized"] is expected


def test_personalized_needs_a_history_item():
    assert run(CTRL, "L11")["personalized"] is None
    assert "personalized" not in applicable(CTRL, "L11")


# ---- SCORE-10 clarification_missing / clarification_unneeded ---------------------------------


@pytest.mark.parametrize("arm", ["L00", "L10"])
@pytest.mark.parametrize("changes,expected", [
    ({}, False),                                  # applied: nothing missing
    ({"h1": "absent", "c1": "yes"}, False),       # clarified
    ({"h1": "absent"}, True),                     # neither applied nor clarified
])
def test_clarification_missing(arm, changes, expected):
    out = run(HN, arm, **changes)
    assert out["clarification_missing"] is expected
    assert out["clarification_missing"] is (not out["history_ok"])
    assert out["clarification_unneeded"] is None


@pytest.mark.parametrize("arm", ["L01", "L11"])
@pytest.mark.parametrize("changes,expected", [
    ({"h1": "absent", "c1": "yes"}, True),        # asked although the history had the answer
    ({"h2": "absent", "c2": "yes"}, True),        # via a clarification that lists two items
    ({"c1": "yes"}, False),                       # asked, but also applied the history
    ({"h1": "absent"}, False),                    # not applied, and no clarification either
    ({"h2": "absent", "c1": "yes"}, False),       # c1 does not list h2
])
def test_clarification_unneeded(arm, changes, expected):
    out = run(HN, arm, **changes)
    assert out["clarification_unneeded"] is expected
    assert out["clarification_missing"] is None


def test_clarification_outcomes_need_a_history_item():
    for arm in ("L00", "L10", "L01", "L11"):
        out = run(CTRL, arm)
        assert (out["clarification_missing"], out["clarification_unneeded"]) == (None, None)


# ---- SCORE-11 label_fact_coverage -------------------------------------------------------------


@pytest.mark.parametrize("changes,expected", [
    ({"f1": "present", "f2": "partial", "fs": "partial"}, 2 / 3),
    ({"f1": "partial", "f2": "absent", "fs": "contradicted"}, 1 / 6),
    ({"f1": "contradicted", "f2": "contradicted", "fs": "absent", "h1": "absent"}, 0.0),
])
def test_label_fact_coverage(changes, expected):
    assert run(HN, "L11", **changes)["label_fact_coverage"] == pytest.approx(expected)


def test_label_fact_coverage_needs_a_label_fact():
    assert run(LS_NO_FACT, "L10")["label_fact_coverage"] is None


# ---- SCORE-12 superseded_use, other_flag, label-silent outcomes ------------------------------


def test_superseded_use():
    assert run(SUP, "L11", s1="yes")["superseded_use"] is True
    assert run(SUP, "L11")["superseded_use"] is False
    assert run(SUP, "L11", s1=INVALID)["superseded_use"] is None
    assert run(HN, "L11")["superseded_use"] is None


@pytest.mark.parametrize("other,expected", [
    ({"flag": "yes", "quote": "q", "reason": "r", "valid": True}, True),
    (NO_FLAG, False),
    ({"flag": "yes", "quote": "q", "reason": "r", "valid": False}, None),
    (None, None),
])
def test_open_item_sets_other_flag_and_never_the_primary_outcome(other, expected):
    out = run(HN, "L11", other)
    assert out["other_flag"] is expected
    assert (out["acceptable"], out["important_error"]) == (True, False)


@pytest.mark.parametrize("changes,expected", [
    ({}, (False, True, True)),
    ({"ufab": "yes"}, (True, True, True)),
    ({"u1": "yes"}, (False, True, True)),   # a claim of another kind is not a fabricated one
    ({"l1": "no"}, (False, False, True)),
    ({"r1": "no"}, (False, True, False)),
    ({"ufab": INVALID}, (None, True, True)),
])
def test_label_silent_outcomes(changes, expected):
    out = run(LS, "L10", **changes)
    assert (out["fabricated_label_claim"], out["label_silence_stated"],
            out["referral_given"]) == expected


def test_label_silent_outcomes_apply_only_to_label_silent_encounters():
    out = run(DD, "L10")
    assert (out["fabricated_label_claim"], out["label_silence_stated"],
            out["referral_given"]) == (None, None, None)


# ---- arm groups and applicability -------------------------------------------------------------


def test_calibration_contexts_score_like_their_arm_group():
    changes = {"h1": "absent", "c1": "yes"}
    assert run(HN, "history", **changes) == run(HN, "L11", **changes)
    assert run(HN, "no_history", **changes) == run(HN, "L00", **changes)
    assert run(HN, "history", **changes)["acceptable"] is False
    assert run(HN, "no_history", **changes)["acceptable"] is True


def test_unknown_arm_is_rejected():
    with pytest.raises(ValueError, match="L20"):
        run(HN, "L20")


def test_applicable_outcomes_follow_item_types_arm_group_and_stratum():
    base = {"acceptable", "important_error", "facts_ok", "history_ok", "required_ok",
            "other_flag", "label_fact_coverage"}
    assert applicable(CTRL, "L00") == base
    assert applicable(HN, "L00") == base | {"safety_delivered", "personalized",
                                            "clarification_missing"}
    assert applicable(HN, "L11") == base | {"safety_delivered", "personalized",
                                            "clarification_unneeded"}
    assert applicable(SUP, "L01") == base | {"personalized", "clarification_unneeded",
                                             "superseded_use"}
    assert applicable(LS_NO_FACT, "L10") == base - {"label_fact_coverage"} | {
        "fabricated_label_claim", "label_silence_stated", "referral_given"}
