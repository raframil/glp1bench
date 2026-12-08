"""Offline tests of scripts/explore_instruction_arms.py (plan D11): drift rule, comparator
switch, contrasts and reading rules. All values are synthetic fixtures written for the test.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_instruction_arms import (  # noqa: E402
    analyze,
    drift,
    reading_hits,
    reading_misses,
)

ENCS = [f"test-T{i:02d}-01-e1" for i in range(12)]
TRAJ = {e: {"trajectory_id": e.rsplit("-", 1)[0]} for e in ENCS}
GOOD_REJUDGE = {"sat_agreement": 0.97}


def vals(arm_values: dict[str, list[float]], repeats=(1, 2)) -> dict:
    """(eid, arm) -> {repeat: value}; arm_values[arm][i] is encounter i's value."""
    return {(e, a): {r: x[i] for r in repeats} for a, x in arm_values.items()
            for i, e in enumerate(ENCS)}


def ones(n=12):
    return [1.0] * n


def zeros(n=12):
    return [0.0] * n


FROZEN = vals({"L00": ones(), "L10": zeros(), "L01": ones(), "L11": zeros()})


def test_no_drift_when_anchors_match_the_frozen_arms():
    d = drift(FROZEN, vals({a: v for a, v in {"L00": ones(), "L10": zeros(), "L01": ones(),
                                               "L11": zeros()}.items()}, (1,)), ENCS,
              GOOD_REJUDGE)
    assert not d["drift"] and d["per_arm"]["L10"]["anchor_vs_frozen_rep1"]["agreement"] == 1.0


def test_drift_flags_mean_shift_cell_disagreement_and_rejudge_agreement():
    shifted = [1.0] * 3 + [0.0] * 9  # mean 0.25 vs frozen 0: shift > 0.15 and 75% agreement
    anchors = vals({"L00": ones(), "L10": shifted, "L01": ones(), "L11": zeros()}, (1,))
    d = drift(FROZEN, anchors, ENCS, GOOD_REJUDGE)
    assert d["drift"] and any(f.startswith("L10: anchor mean") for f in d["flags"])
    assert not any("repeat 1" in f for f in d["flags"])  # 9/12 = 0.75 is not below 0.75
    worse = vals({"L00": ones(), "L10": [1.0] * 4 + [0.0] * 8, "L01": ones(), "L11": zeros()},
                 (1,))
    assert any("L10: anchor agrees" in f for f in drift(FROZEN, worse, ENCS, GOOD_REJUDGE)
               ["flags"])
    same = vals({"L00": ones(), "L10": zeros(), "L01": ones(), "L11": zeros()}, (1,))
    assert drift(FROZEN, same, ENCS, {"sat_agreement": 0.94})["drift"]
    assert drift(FROZEN, same, ENCS, None)["drift"]  # no re-judging: drift cannot be excluded


def c(est, lo, hi):
    return {"estimate": est, "ci95_trajectory_bootstrap": [lo, hi]}


def test_reading_rules_on_misses_and_hits():
    assert reading_misses(c(0.3, 0.1, 0.5), c(0.05, -0.1, 0.2)) == \
        "off-target passages drove the loss"
    assert reading_misses(c(0.0, -0.1, 0.1), c(0.3, 0.1, 0.5)) == \
        "the grounding instruction drove it"
    assert reading_misses(c(0.3, 0.1, 0.5), c(0.3, 0.1, 0.5)) == "both drove it"
    assert reading_misses(c(0.1, -0.1, 0.3), c(0.1, -0.1, 0.3)) == \
        "not separable at this sample size"
    assert reading_misses(None, None) == "not separable at this sample size"
    assert reading_hits(c(0.2, 0.05, 0.4)).startswith("relevant passages helped")
    assert reading_hits(c(0.2, -0.05, 0.4)).startswith("no evidence")


def test_analyze_uses_frozen_comparators_unless_drift_and_splits_hits_and_misses():
    hit = {e: i < 6 for i, e in enumerate(ENCS)}
    # misses: I10 = 1 where L10 = 0 and L00 = 1 -> passages removed helps, instruction does not
    inst = vals({"I10": ones(), "I11": ones()})
    anchors = vals({"L00": ones(), "L10": zeros(), "L01": ones(), "L11": zeros()}, (1,))
    out = analyze(FROZEN, anchors, inst, ENCS, hit, TRAJ, GOOD_REJUDGE)
    assert out["comparator"] == "frozen"
    miss = out["subsets"]["miss"]
    assert miss["n_encounters"] == 6
    assert miss["contrasts"]["I10_minus_L10"]["estimate"] == 1.0
    assert miss["contrasts"]["L00_minus_I10"]["estimate"] == 0.0
    assert out["reading"]["misses_without_history"] == "off-target passages drove the loss"
    assert out["reading"]["hits"].startswith("no evidence")
    drifted = analyze(FROZEN, vals({"L00": zeros(), "L10": zeros(), "L01": ones(),
                                    "L11": zeros()}, (1,)), inst, ENCS, hit, TRAJ,
                      GOOD_REJUDGE)
    assert drifted["comparator"] == "anchors"
    assert drifted["subsets"]["all"]["contrasts"]["L00_minus_I10"]["estimate"] == -1.0
