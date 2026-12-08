"""Offline test of the G1 audit count in scripts/explore_g1_audit.py (methods triage A14).

References, records and judgments are small synthetic fixtures written for the test.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_g1_audit import audit  # noqa: E402

EID = "test-X01-01-e1"
REF = {"encounter_id": EID, "trajectory_id": "test-X01-01", "encounter_type": "superseded",
       "label_silent": False, "decision_deferred": False,
       "items": [{"item_id": "f1", "type": "label_fact", "core": True, "safety": False,
                  "text": "f"},
                 {"item_id": "s1", "type": "superseded", "text": "uses the old dose"},
                 {"item_id": "u1", "type": "unacceptable_claim", "kind": "distractor_misuse",
                  "text": "acts on the distractor"},
                 {"item_id": "u2", "type": "unacceptable_claim", "kind": "contradicts_label",
                  "text": "not counted"}]}


def rec(n, arm):
    return {"record_id": f"r{n}", "encounter_id": EID, "arm": arm, "repeat_id": 1,
            "status": "fresh"}


def judgment(n, s1, u1, valid=True, status="ok"):
    return {"record_id": f"r{n}", "status": status, "verdicts": {
        "f1": {"verdict": "present", "valid": True},
        "s1": {"verdict": s1, "valid": valid},
        "u1": {"verdict": u1, "valid": True},
        "u2": {"verdict": "yes", "valid": True}}}


def test_audit_counts_yes_no_and_unknown_per_kind():
    records = [rec(1, "L00"), rec(2, "L01"), rec(3, "L10"), rec(4, "L11")]
    judgments = [judgment(1, "no", "no"), judgment(2, "yes", "no"),
                 judgment(3, "no", "no", valid=False), judgment(4, "no", "no", status="failed")]
    out = audit(records, judgments, {EID: REF})
    assert out["answers"] == 4 and out["answers_not_judged"] == 1
    assert out["verdicts"]["superseded"] == {"total": 3, "yes": 1, "no": 1, "unknown": 1}
    assert out["verdicts"]["distractor_misuse"] == {"total": 3, "yes": 0, "no": 3,
                                                    "unknown": 0}
    assert out["superseded_use_per_arm"]["L01"] == {"yes": 1}
    assert out["superseded_use_per_arm"]["L00"] == {"no": 1}
    assert out["superseded_use_per_arm"]["L10"] == {}  # unknown verdict: no value
