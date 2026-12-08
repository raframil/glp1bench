"""Offline tests of scripts/explore_d11_anchor_comparator.py (plan D11-S): which repeats each
comparator variant uses, the contrasts per variant, the anchor mean shift, the executor
difference and the reproduction check. All values are synthetic fixtures written for the test."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_d11_anchor_comparator import (  # noqa: E402
    PRIMARY,
    VARIANTS,
    analyze,
    reproduction,
    variant_cells,
)

ENCS = [f"test-T{i:02d}-01-e1" for i in range(12)]
TRAJ = {e: {"trajectory_id": e.rsplit("-", 1)[0]} for e in ENCS}
HIT = {e: i < 6 for i, e in enumerate(ENCS)}


def vals(arm_values: dict[str, dict[int, float]]) -> dict:
    """(eid, arm) -> {repeat: value}, the same value for every encounter."""
    return {(e, a): dict(reps) for a, reps in arm_values.items() for e in ENCS}


# Frozen: L00 = 1 in both repeats, L10/L01/L11 differ between repeats.
FROZEN = vals({"L00": {1: 1.0, 2: 1.0}, "L10": {1: 1.0, 2: 0.0}, "L01": {1: 1.0, 2: 1.0},
               "L11": {1: 0.0, 2: 1.0}})
ANCHORS = vals({"L00": {1: 0.0}, "L10": {1: 1.0}, "L01": {1: 1.0}, "L11": {1: 1.0}})
INSTRUCTION = vals({"I10": {1: 1.0, 2: 0.0}, "I11": {1: 0.0, 2: 0.0}})


def estimate(result: dict, variant: str, contrast: str, subset: str = "all") -> float:
    return result["variants"][variant]["subsets"][subset]["contrasts"][contrast]["estimate"]


def test_variants_take_the_intended_repeats():
    maps = variant_cells(FROZEN, ANCHORS, INSTRUCTION)
    e = ENCS[0]
    assert set(maps) == set(VARIANTS)
    assert maps[PRIMARY][(e, "L10")] == 0.5 and maps[PRIMARY][(e, "I10")] == 0.5
    assert maps["anchor_comparator"][(e, "L00")] == 0.0
    assert maps["anchor_comparator"][(e, "I10")] == 0.5
    assert maps["anchor_comparator_i_rep1"][(e, "I10")] == 1.0
    assert maps["luna_rep1"][(e, "L11")] == 0.0 and maps["luna_rep1"][(e, "I10")] == 1.0
    assert maps["luna_rep2"][(e, "L11")] == 1.0 and maps["luna_rep2"][(e, "I10")] == 0.0


def test_contrasts_change_with_the_comparator_and_report_the_mean_shift():
    glm = vals({"L00": {1: 0.0}, "L10": {1: 1.0}, "L01": {1: 1.0}, "L11": {1: 1.0},
                "I10": {1: 1.0}, "I11": {1: 0.0}})
    out = analyze(FROZEN, ANCHORS, INSTRUCTION, ENCS, HIT, TRAJ, glm)
    assert estimate(out, PRIMARY, "L00_minus_I10") == pytest.approx(0.5)
    assert estimate(out, "anchor_comparator", "L00_minus_I10") == pytest.approx(-0.5)
    assert estimate(out, "anchor_comparator_i_rep1", "L00_minus_I10") == pytest.approx(-1.0)
    assert estimate(out, "luna_rep1", "L00_minus_I10") == pytest.approx(0.0)
    assert estimate(out, "luna_rep2", "L00_minus_I10") == pytest.approx(1.0)
    assert estimate(out, "anchor_comparator", "L10_minus_I10", "miss") == pytest.approx(0.5)
    assert out["anchor_minus_frozen_means"]["all"]["L00"] == pytest.approx(-1.0)
    assert out["anchor_minus_frozen_means"]["hit"]["L10"] == pytest.approx(0.5)
    # GLM equals the like-for-like variant cell by cell: every executor difference is zero.
    diff = out["executor_difference_glm_rep1_minus"]["anchor_comparator_i_rep1"]
    assert all(c["estimate"] == pytest.approx(0.0) for s in diff.values() for c in s.values())
    row = next(r for r in out["summary"]
               if (r["subset"], r["contrast"]) == ("all", "L00_minus_I10"))
    assert row["anchor_comparator"]["estimate"] == pytest.approx(-0.5)
    assert row["anchor_comparator"]["n_encounters"] == 12


def test_no_executor_difference_without_a_glm_run():
    assert "executor_difference_glm_rep1_minus" not in analyze(
        FROZEN, ANCHORS, INSTRUCTION, ENCS, HIT, TRAJ)


def test_reproduction_check_detects_a_mismatch():
    out = analyze(FROZEN, ANCHORS, INSTRUCTION, ENCS, HIT, TRAJ)
    d11 = {"subsets": {s: {"contrasts": dict(v["contrasts"])}
                       for s, v in out["variants"][PRIMARY]["subsets"].items()}}
    d15 = {"executors": {"luna_rep1": {s: {"contrasts": dict(v["contrasts"])}
                                       for s, v in out["variants"]["luna_rep1"]
                                       ["subsets"].items()}}}
    assert reproduction(out, d11, d15) == {"frozen_comparator_equals_d11_analysis": True,
                                           "luna_rep1_equals_d15_analysis": True}
    changed = dict(d11["subsets"]["all"]["contrasts"]["L00_minus_I10"], estimate=0.0)
    d11["subsets"]["all"]["contrasts"]["L00_minus_I10"] = changed
    assert not reproduction(out, d11, None)["frozen_comparator_equals_d11_analysis"]
