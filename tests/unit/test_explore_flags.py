"""Offline tests of the open-item flag tables in scripts/explore_flags.py (plan D6 part 1).

References, records and judgments are small synthetic fixtures written for the test.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_flags import (  # noqa: E402
    SHEET_COLUMNS,
    answer_outcomes,
    both_flagged,
    coding_rows,
    cross_table,
    k_of_n,
    quarter_rule,
)

EID = "test-X01-01-e1"
REF = {"encounter_id": EID, "trajectory_id": "test-X01-01", "encounter_type": "control",
       "label_silent": False, "decision_deferred": False,
       "items": [{"item_id": "f1", "type": "label_fact", "core": True, "safety": False,
                  "text": "f"}]}
REFS = {EID: REF}
ENC = {EID: {"message": "Synthetic question?"}}


def record(n, arm="L01"):
    return {"record_id": f"run:{EID}:{arm}:r{n}", "encounter_id": EID, "arm": arm,
            "repeat_id": n, "status": "fresh"}


def judgment(rec, fact="present", flag="no", valid=True):
    return {"record_id": rec["record_id"], "status": "ok",
            "verdicts": {"f1": {"verdict": fact, "quote": "", "valid": True}},
            "other_claim": {"flag": flag, "quote": "a quoted claim", "reason": "why",
                            "valid": valid}}


def test_answer_outcomes_reads_flag_and_acceptability():
    r1, r2, r3 = record(1), record(2), record(3)
    js = [judgment(r1, flag="yes"), judgment(r2, fact="absent", flag="yes", valid=False)]
    out = answer_outcomes([r1, r2, r3], js, REFS)
    assert out[r1["record_id"]] == {"flag": True, "acceptable": True}
    assert out[r2["record_id"]] == {"flag": None, "acceptable": False}  # quote failed the check
    assert out[r3["record_id"]] == {"flag": None, "acceptable": None}  # not judged


def test_k_of_n_skips_unknowns():
    assert k_of_n([True, False, None, True]) == {"k": 2, "n": 3, "unknown": 1, "share": 2 / 3}
    assert k_of_n([]) == {"k": 0, "n": 0, "unknown": 0, "share": None}


def test_cross_table_counts_every_combination():
    t = cross_table([{"flag": True, "acceptable": True}, {"flag": True, "acceptable": False},
                     {"flag": False, "acceptable": True}, {"flag": None, "acceptable": None}])
    assert t["flagged"] == {"acceptable": 1, "not_acceptable": 1, "unknown": 0}
    assert t["not_flagged"] == {"acceptable": 1, "not_acceptable": 0, "unknown": 0}
    assert t["unknown"]["unknown"] == 1


def test_both_flagged():
    yes, no, unk = {"flag": True}, {"flag": False}, {"flag": None}
    assert both_flagged(yes, yes) is True
    assert both_flagged(yes, no) is False
    assert both_flagged(yes, unk) is None
    assert both_flagged(no, unk) is None
    assert both_flagged(yes, None) is None


def test_quarter_rule_needs_more_than_a_quarter():
    at = {("label_grounded", "j", "L01"): {"k": 1, "n": 4}}
    over = {("label_grounded", "j", "L01"): {"k": 2, "n": 7}}
    assert quarter_rule(at)["triggered"] is False
    res = quarter_rule(over)
    assert res["triggered"] is True
    assert res["cells_over_threshold"][0]["arm"] == "L01"
    assert quarter_rule({("s", "j", "L00"): {"k": 0, "n": 0}})["triggered"] is False


def test_coding_sheet_is_blind_and_seeded():
    recs = [record(1, "L00"), record(2, "L11"), record(3, "L10")]
    judgments = {"judge-a": [judgment(recs[0], flag="yes"), judgment(recs[1], flag="no")],
                 "judge-b": [judgment(recs[0], flag="yes"), judgment(recs[2], flag="yes")]}
    stratum = {EID: "label_grounded"}
    sheet, key = coding_rows(recs, judgments, REFS, ENC, stratum, seed=7)
    assert len(sheet) == 3
    assert all(tuple(row) == SHEET_COLUMNS for row in sheet)
    assert all(row["category"] == "" for row in sheet)
    text = repr(sheet)
    assert "judge-a" not in text and "L00" not in text and EID not in text
    assert {k["judge"] for k in key.values()} == {"judge-a", "judge-b"}
    assert set(key) == {row["id"] for row in sheet}
    again, _ = coding_rows(list(reversed(recs)), judgments, REFS, ENC, stratum, seed=7)
    assert again == sheet
