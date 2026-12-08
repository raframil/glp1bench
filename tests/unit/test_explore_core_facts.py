"""Offline tests of scripts/explore_core_facts.py (the N2 core-fact breakdown).

References, verdicts and records are small synthetic fixtures written for the test.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_core_facts import cell_means, subset_means  # noqa: E402

REF = {"encounter_id": "test-X01-01-e1", "trajectory_id": "test-X01-01",
       "encounter_type": "label_only", "label_silent": False, "decision_deferred": False,
       "items": [
           {"item_id": "f1", "type": "label_fact", "core": True, "safety": True, "text": "f"},
           {"item_id": "u1", "type": "unacceptable_claim", "kind": "contradicts_label",
            "text": "bad"}]}
REFS = {REF["encounter_id"]: REF}
E = REF["encounter_id"]


def record(record_id, arm):
    return {"record_id": record_id, "encounter_id": E, "arm": arm}


def judgment(f1, u1="no", status="ok"):
    verdicts = {k: {"verdict": x, "quote": "", "valid": True}
                for k, x in {"f1": f1, "u1": u1}.items()}
    return {"status": status, "verdicts": verdicts, "other_claim": None}


def test_cell_means_average_repeats_and_skip_failed_judgments():
    records = [record("a", "L00"), record("b", "L00"), record("c", "L10"), record("d", "L10")]
    judgments = {"a": judgment("present"), "b": judgment("absent"),
                 "c": judgment("absent", u1="yes"), "d": judgment("present", status="failed")}
    facts = cell_means(records, judgments, REFS, [E], "facts_ok")
    errors = cell_means(records, judgments, REFS, [E], "important_error")
    assert facts == {(E, "L00"): 0.5, (E, "L10"): 0.0}
    assert errors == {(E, "L00"): 0.0, (E, "L10"): 1.0}


def test_subset_means_need_all_four_arms():
    cells = {(E, a): 1.0 for a in ("L00", "L10", "L01")}
    assert subset_means(cells, [E]) == {"n_encounters": 0, "per_arm": dict.fromkeys(
        ("L00", "L10", "L01", "L11"))}
    cells[(E, "L11")] = 0.0
    assert subset_means(cells, [E])["per_arm"]["L11"] == 0.0
