"""Offline tests of the helpers in scripts/explore_examples.py (writing triage §5).

References, records and judgments are small synthetic fixtures written for the test.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_examples import count, judged, passages, per_arm_counts  # noqa: E402

REF = {"encounter_id": "test-X01-01-e1", "trajectory_id": "test-X01-01",
       "encounter_type": "control", "label_silent": False, "decision_deferred": False,
       "items": [{"item_id": "f1", "type": "label_fact", "core": True, "safety": False,
                  "text": "f", "evidence": [{"chunk_id": "doc:0002", "quote": "q"}]}]}

USER = ("Today's date: 2026-07-01\nQuestion: q?\n\nEvidence passages:\n"
        "[E1] Source: A | Section: one | Labeling for: patients\nbody one\n\n"
        "[E2] Source: A | Section: two | Labeling for: patients\nbody [E9] Source: inline\n")


def record(arm, chunks=("doc:0001", "doc:0002")):
    return {"record_id": f"run:x:{arm}:r1", "arm": arm, "messages": {"user": USER},
            "retrieval": {"selected": [{"chunk_id": c} for c in chunks]}}


def test_passage_headers_are_paired_with_chunks_and_evidence_is_marked():
    ps = passages(record("L10"), REF)
    assert [p["header"][:4] for p in ps] == ["[E1]", "[E2]"]
    assert [p["reference_evidence"] for p in ps] == [False, True]


def test_header_and_chunk_counts_must_agree():
    with pytest.raises(SystemExit):
        passages(record("L10", chunks=("doc:0001",)), REF)


def test_oracle_arms_are_scored_as_their_frozen_twins():
    j = {"status": "ok", "verdicts": {"f1": {"verdict": "partial", "valid": True}},
         "other_claim": {"flag": "no", "valid": True}}
    out = judged(record("O11"), j, REF)
    assert out == {"acceptable": True, "other_flag": False, "verdicts": {"f1": "partial"}}
    assert judged(record("L00"), {"status": "failed"}, REF) is None


def test_counts_per_arm_and_judge():
    answers = [{"arm": "L00", "judges": {"a": {"acceptable": True}, "b": {"acceptable": None}}},
               {"arm": "L00", "judges": {"a": {"acceptable": False}}},
               {"arm": "O10", "judges": {"a": {"acceptable": True}}}]
    assert per_arm_counts(answers, ("a", "b")) == {"a": {"L00": "1/2", "O10": "1/1"},
                                                   "b": {"L00": "0/1"}}
    assert count([True, None, False]) == "1/3"
