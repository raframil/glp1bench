"""Offline tests of the strict threshold in scripts/explore_strict_threshold.py (plan D5).

References, verdicts and records are small synthetic fixtures written for the test.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_strict_threshold import (  # noqa: E402
    STRICT_RULES,
    partial_counts,
    reading_rule,
    strict_judgments,
    strict_verdicts,
)

from glp1rag.scoring import score  # noqa: E402

REF = {"encounter_id": "test-X01-01-e1", "trajectory_id": "test-X01-01",
       "encounter_type": "history_needed", "label_silent": False, "decision_deferred": False,
       "items": [
           {"item_id": "f1", "type": "label_fact", "core": True, "safety": True, "text": "f"},
           {"item_id": "f2", "type": "label_fact", "core": False, "safety": False, "text": "f"},
           {"item_id": "h1", "type": "history_application", "safety": False, "text": "h"},
           {"item_id": "c1", "type": "clarification", "for_items": ["h1"], "text": "ask"},
           {"item_id": "u1", "type": "unacceptable_claim", "kind": "contradicts_label",
            "text": "bad"}]}
REFS = {REF["encounter_id"]: REF}


def v(**verdicts):
    return {k: {"verdict": x, "quote": "", "valid": True} for k, x in verdicts.items()}


def judgment(verdicts, record_id="r1"):
    return {"record_id": record_id, "encounter_id": REF["encounter_id"], "status": "ok",
            "verdicts": verdicts, "other_claim": None}


def strict_score(arm, verdicts, outcome):
    (j,) = strict_judgments([judgment(verdicts)], REFS, STRICT_RULES[outcome])
    return score(REF, arm, j["verdicts"])[outcome]


def test_only_partial_on_the_named_items_becomes_absent():
    out = strict_verdicts(v(f1="partial", f2="partial", h1="present"), {"f1", "h1"})
    assert out["f1"]["verdict"] == "absent"
    assert out["f2"]["verdict"] == "partial"
    assert out["h1"]["verdict"] == "present"


def test_invalid_entries_stay_invalid_and_missing_ones_stay_missing():
    entry = {"verdict": "partial", "quote": "x", "valid": False}
    out = strict_verdicts({"f1": entry, "h1": None}, {"f1", "h1"})
    assert out["f1"]["verdict"] == "absent" and out["f1"]["valid"] is False
    assert out["h1"] is None


def test_partial_core_fact_fails_strict_but_not_frozen_acceptability():
    verdicts = v(f1="partial", f2="absent", h1="present", c1="no", u1="no")
    assert score(REF, "L01", verdicts)["acceptable"] is True
    assert strict_score("L01", verdicts, "acceptable") is False


def test_partial_non_core_fact_does_not_matter():
    verdicts = v(f1="present", f2="partial", h1="present", c1="no", u1="no")
    assert strict_score("L01", verdicts, "acceptable") is True


def test_partial_history_fails_in_history_arms():
    verdicts = v(f1="present", f2="absent", h1="partial", c1="no", u1="no")
    assert strict_score("L01", verdicts, "acceptable") is False


def test_clarification_credit_still_meets_history_without_history():
    verdicts = v(f1="present", f2="absent", h1="partial", c1="yes", u1="no")
    assert strict_score("L00", verdicts, "acceptable") is True
    assert strict_score("L00", v(f1="present", f2="absent", h1="partial", c1="no", u1="no"),
                        "acceptable") is False


def test_important_error_is_unchanged():
    verdicts = v(f1="contradicted", f2="absent", h1="present", c1="no", u1="no")
    assert strict_score("L01", verdicts, "acceptable") is False
    j = strict_judgments([judgment(verdicts)], REFS, STRICT_RULES["acceptable"])[0]
    assert score(REF, "L01", j["verdicts"])["important_error"] is True


def test_strict_safety_needs_present():
    assert strict_score("L00", v(f1="partial", f2="absent", h1="absent", c1="no", u1="no"),
                        "safety_delivered") is False
    assert strict_score("L00", v(f1="present", f2="absent", h1="absent", c1="no", u1="no"),
                        "safety_delivered") is True


def test_failed_judgments_pass_through():
    failed = {"record_id": "r9", "encounter_id": REF["encounter_id"], "status": "failed",
              "verdicts": None}
    assert strict_judgments([failed], REFS, STRICT_RULES["acceptable"]) == [failed]


def test_partial_counts_per_category():
    records = [{"record_id": "r1", "encounter_id": REF["encounter_id"], "arm": "L01",
                "status": "fresh"},
               {"record_id": "r2", "encounter_id": REF["encounter_id"], "arm": "L01",
                "status": "failed"}]
    js = [judgment(v(f1="partial", f2="partial", h1="partial", c1="no", u1="no"))]
    out = partial_counts(records, js, REFS, {REF["encounter_id"]})["L01"]
    assert out["core_fact"] == {"partial": 1, "known_verdicts": 1, "unknown_verdicts": 0,
                                "share": 1.0}
    assert out["safety"]["partial"] == 1  # f1 is core and safety
    assert out["history"]["partial"] == 1


def _c(l01, inter):
    return {"L01_minus_L00": {"estimate": l01}, "interaction": {"estimate": inter}}


def test_reading_rule_kept_and_changed():
    assert reading_rule(_c(0.2, -0.1), _c(0.05, -0.02))["signs_kept"] is True
    changed = reading_rule(_c(0.2, -0.1), _c(-0.1, -0.02))
    assert changed["signs_kept"] is False
    assert changed["contrasts"]["L01_minus_L00"]["same_sign"] is False
    assert reading_rule(_c(0.2, -0.1), _c(0.0, -0.02))["signs_kept"] is False
