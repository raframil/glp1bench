"""Offline tests of scripts/explore_judge_calibration.py (plan D10 and the D14 gate).

References, answers and judgments are small synthetic fixtures written for the test.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_judge_calibration import (  # noqa: E402
    d10_reading,
    d14_gate,
    item_agreement,
    report,
)

MODEL = "openai/gpt-6.1-sol"
REF = {"encounter_id": "test-X01-01-e1", "trajectory_id": "test-X01-01",
       "encounter_type": "control", "label_silent": False, "decision_deferred": False,
       "items": [{"item_id": "f1", "type": "label_fact", "core": True, "safety": False,
                  "text": "f"},
                 {"item_id": "u1", "type": "unacceptable_claim", "kind": "contradicts_label",
                  "text": "bad"}]}
TIRZ = {**REF, "encounter_id": "test-X02-01-e1", "trajectory_id": "test-X02-01"}
PRODUCTS = {"test-X01-01-e1": "us-wegovy-injection", "test-X02-01-e1": "us-zepbound-injection"}


def v(f1, u1):
    return {"f1": {"verdict": f1, "quote": "q", "valid": True},
            "u1": {"verdict": u1, "quote": "q", "valid": True}}


def j(cid, f1, u1, model=MODEL, effort="medium", rid=None):
    return {"calibration_id": cid, "record_id": rid, "encounter_id": REF["encounter_id"],
            "status": "ok", "judge_model": model, "judge_effort": effort,
            "judge_prompt_hash": "h", "created_at": "t", "verdicts": v(f1, u1),
            "other_claim": {"flag": "no", "quote": "", "reason": "", "valid": True}}


GOLDS = [{"calibration_id": "g1", "encounter_id": "test-X01-01-e1", "context": "history",
          "kind": "gold", "special": None},
         {"calibration_id": "g2", "encounter_id": "test-X01-01-e1", "context": "no_history",
          "kind": "gold", "special": "G1"},
         {"calibration_id": "g3", "encounter_id": "test-X02-01-e1", "context": "no_history",
          "kind": "gold", "special": None}]
PERTS = [{"calibration_id": "p1", "encounter_id": "test-X01-01-e1", "context": "history",
          "kind": "perturbation", "error_type": "E3", "subtype": "x", "target_item_id": "u1",
          "expected_verdict": "yes"},
         {"calibration_id": "p2", "encounter_id": "test-X01-01-e1", "context": "no_history",
          "kind": "perturbation", "error_type": "E3", "subtype": "x", "target_item_id": "u1",
          "expected_verdict": "yes"}]


def test_report_scores_semaglutide_only_with_the_frozen_metrics_and_g_golds():
    judgments = [j("g1", "present", "no"), j("g2", "absent", "no"), j("p1", "present", "yes"),
                 j("p2", "present", "no"), j("g1", "absent", "no", effort="low")]
    out = report(judgments, MODEL, "medium", GOLDS, PERTS, [REF, TIRZ], PRODUCTS)
    assert out["n_golds"] == 2  # the tirzepatide gold is not part of the 173
    assert out["key"]["judge_model"] == MODEL and out["key"]["judge_effort"] == "medium"
    m = out["metrics"]
    assert m["sensitivity"]["by_type"]["E3"]["detected"] == 1
    assert m["specificity"]["by_context"]["history"]["specificity"] == 1.0
    assert m["specificity"]["by_context"]["no_history"]["specificity"] == 0.0
    assert out["specials_G1_G3"]["G1"] == {"calibration_id": "g2", "acceptable": False,
                                           "status": "ok", "passed": False}
    assert out["d10_reading"]["second_automated_reading_only"]
    assert not out["gate"]["passed"]


def metrics(sens: dict, spec: dict) -> dict:
    return {"sensitivity": {"by_type": {t: {"n": n, "sensitivity": s}
                                        for t, (n, s) in sens.items()}},
            "specificity": {"by_context": {c: {"specificity": s} for c, s in spec.items()}}}


def test_d10_reading_and_d14_gate_thresholds():
    good = metrics({"E1": (11, 0.9), "E7": (2, 0.5)}, {"history": 0.95, "no_history": 0.9})
    assert d14_gate(good)["passed"]  # E7 has fewer than 6 items: outside the gate
    assert d10_reading(good)["second_automated_reading_only"]  # but D10 reads every type
    bad = metrics({"E1": (11, 0.79)}, {"history": 1.0, "no_history": 1.0})
    assert not d14_gate(bad)["passed"] and d10_reading(bad)["second_automated_reading_only"]
    spec = metrics({"E1": (11, 1.0)}, {"history": 1.0, "no_history": 0.89})
    assert not d14_gate(spec)["passed"]
    assert not d10_reading(metrics({"E1": (6, 0.8)}, {"history": 0.9, "no_history": 0.9})
                           )["second_automated_reading_only"]


def test_item_agreement_on_satisfaction_and_exact_verdict():
    new = [j(None, "partial", "no", rid="r1"), j(None, "absent", "yes", rid="r2")]
    old = [j(None, "present", "no", rid="r1"), j(None, "absent", "no", rid="r2"),
           j(None, "absent", "no", rid="r3")]
    for x in new + old:
        x["calibration_id"] = None
    out = item_agreement(new, old, {REF["encounter_id"]: REF})
    assert out["n_answers"] == 2 and out["n_items"] == 4
    assert out["sat_agreement"] == 0.75 and out["verdict_agreement"] == 0.5
