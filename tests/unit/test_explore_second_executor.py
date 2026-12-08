"""Offline tests of scripts/explore_second_executor.py (plan D15): repeat-1 selection, the
per-executor contrasts on all/hits/misses, the paired executor difference, the reading rule and
the accounting. All values are synthetic fixtures written for the test."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_second_executor import (  # noqa: E402
    CONTRASTS,
    DECOMPOSITION,
    MAIN_PATTERN,
    OTHERWISE,
    analyze,
    answer_lengths,
    executor_difference,
    includes_zero,
    reading_rule,
    repeat_cells,
    run_accounting,
)

ENCS = [f"test-T{i:02d}-01-e1" for i in range(12)]
TRAJ = {e: {"trajectory_id": e.rsplit("-", 1)[0]} for e in ENCS}
HIT = {e: i < 6 for i, e in enumerate(ENCS)}


def vals(arm_values: dict[str, list[float]], repeats=(1,)) -> dict:
    return {(e, a): {r: x[i] for r in repeats} for a, x in arm_values.items()
            for i, e in enumerate(ENCS)}


def ones(n=12):
    return [1.0] * n


def zeros(n=12):
    return [0.0] * n


def half(n=12):
    return [1.0 if i % 2 else 0.0 for i in range(n)]


def test_contrasts_are_the_five_frozen_ones_and_the_d11_four():
    assert list(CONTRASTS) == ["L01_minus_L00", "L11_minus_L10", "L10_minus_L00",
                               "L11_minus_L01", "interaction", "L00_minus_I10",
                               "L10_minus_I10", "L01_minus_I11", "L11_minus_I11"]
    assert CONTRASTS["interaction"] == {"L11": 1, "L01": -1, "L10": -1, "L00": 1}


def test_repeat_one_is_selected_and_unscorable_repeats_are_skipped():
    values = {("e", "L00"): {1: 1.0, 2: 0.0}, ("e", "L10"): {2: 1.0}}
    assert repeat_cells(values, 1) == {("e", "L00"): 1.0}
    assert repeat_cells(values, 2) == {("e", "L00"): 0.0, ("e", "L10"): 1.0}


def c(est, lo, hi):
    return {"estimate": est, "ci95_trajectory_bootstrap": [lo, hi]}


def block(all_c: dict, hit_c: dict) -> dict:
    return {"all": {"contrasts": all_c}, "hit": {"contrasts": hit_c}}


def test_reading_rule_is_applied_mechanically():
    held = block({"L01_minus_L00": c(0.2, 0.05, 0.4), "L10_minus_L00": c(0.0, -0.1, 0.1),
                  "L00_minus_I10": c(0.1, 0.02, 0.2)}, {"L10_minus_I10": c(0.3, 0.1, 0.5)})
    out = reading_rule(held)
    assert out["main_pattern"]["held"] and out["main_pattern"]["reading"] == MAIN_PATTERN
    assert out["decomposition"]["held"] and out["decomposition"]["reading"] == DECOMPOSITION
    # L10-L00 excludes 0 -> the main pattern does not hold; a hit interval touching 0 fails
    not_held = block({"L01_minus_L00": c(0.2, 0.05, 0.4), "L10_minus_L00": c(0.2, 0.01, 0.4),
                      "L00_minus_I10": c(0.1, 0.02, 0.2)}, {"L10_minus_I10": c(0.2, 0.0, 0.4)})
    out = reading_rule(not_held)
    assert not out["main_pattern"]["held"] and out["main_pattern"]["reading"] == OTHERWISE
    assert not out["decomposition"]["held"]
    assert out["decomposition"]["conditions"] == {
        "L00_minus_I10_positive_interval_excludes_0": True,
        "L10_minus_I10_on_hits_positive_interval_excludes_0": False}
    # a negative contrast whose interval excludes 0 is not "> 0"
    neg = block({"L01_minus_L00": c(-0.2, -0.4, -0.05), "L10_minus_L00": c(0.0, -0.1, 0.1),
                 "L00_minus_I10": c(-0.1, -0.2, -0.02)}, {"L10_minus_I10": c(0.3, 0.1, 0.5)})
    assert not reading_rule(neg)["main_pattern"]["held"]
    assert reading_rule(neg, reference=True)["decomposition"]["reading"].startswith(
        "conditions not met")
    # a missing contrast (too few encounters) never counts as "includes 0"
    assert not includes_zero(None)
    missing = block({"L01_minus_L00": c(0.2, 0.05, 0.4), "L10_minus_L00": None,
                     "L00_minus_I10": None}, {"L10_minus_I10": None})
    assert not any(v["held"] for v in reading_rule(missing).values())


def test_executor_difference_is_paired_by_encounter():
    glm = repeat_cells(vals({"L00": zeros(), "L01": ones()}), 1)  # L01-L00 = 1 everywhere
    luna = repeat_cells(vals({"L00": zeros(), "L01": half()}), 1)  # L01-L00 = 0.5 on average
    d = executor_difference(glm, luna, ENCS, CONTRASTS["L01_minus_L00"], TRAJ)
    assert d["estimate"] == pytest.approx(0.5) and d["n_encounters"] == 12
    lo, hi = d["ci95_trajectory_bootstrap"]
    assert lo <= 0.5 <= hi
    del luna[(ENCS[0], "L01")]  # an encounter missing for one executor drops out of the pair
    assert executor_difference(glm, luna, ENCS, CONTRASTS["L01_minus_L00"],
                               TRAJ)["n_encounters"] == 11
    assert executor_difference(glm, luna, ENCS[:2], CONTRASTS["L01_minus_L00"], TRAJ) is None


def test_analyze_uses_repeat_one_for_both_and_two_repeats_for_luna_reference():
    glm = vals({"L00": zeros(), "L10": zeros(), "L01": ones(), "L11": ones(), "I10": zeros(),
                "I11": ones()})
    luna = {k: {**v, 2: 0.0 if k[1] == "L01" else v[1]}  # repeat 2 differs: L01 = 0 there
            for k, v in glm.items()}
    out = analyze(glm, luna, ENCS, HIT, TRAJ)
    ex = out["executors"]
    assert ex["glm"]["all"]["contrasts"]["L01_minus_L00"]["estimate"] == 1.0
    assert ex["luna_rep1"]["all"]["contrasts"]["L01_minus_L00"]["estimate"] == 1.0
    assert ex["luna_two_repeats_reference"]["all"]["contrasts"]["L01_minus_L00"]["estimate"] \
        == 0.5
    assert ex["glm"]["hit"]["n_encounters"] == 6 and ex["glm"]["miss"]["n_encounters"] == 6
    diff = out["executor_difference_glm_minus_luna_rep1"]
    assert set(diff) == {"all", "hit", "miss"} and set(diff["all"]) == set(CONTRASTS)
    assert diff["all"]["L01_minus_L00"]["estimate"] == 0.0
    rule = out["reading_rule"]["glm"]
    assert rule["main_pattern"]["held"]  # L01-L00 = 1, L10-L00 = 0 with a zero-width interval
    assert not rule["decomposition"]["held"]  # L00-I10 = 0
    assert set(out["reading_rule"]) == {"glm", "luna_rep1_reference"}


def rec(eid, arm, rep, status="fresh", answer="one two three [E1]", **kw):
    return {"record_id": f"{eid}:{arm}:r{rep}:{status}", "encounter_id": eid, "arm": arm,
            "repeat_id": rep, "status": status, "answer": answer, **kw}


def test_answer_lengths_and_run_accounting():
    records = [rec(ENCS[0], "L00", 1), rec(ENCS[1], "L00", 1, answer="a b c d e"),
               rec(ENCS[0], "I10", 1, status="failed", answer=None,
                   error={"type": "provider_error"}, response_provider="Novita",
                   openrouter={"provider_check": "mismatch"}),
               rec(ENCS[0], "I10", 1, response_model="z-ai/glm-5.3-flash-20260826",
                   response_provider="Z.AI", openrouter={"provider_check": "ok"}),
               rec(ENCS[0], "L00", 2), rec("other-e1", "L00", 1)]
    lengths = answer_lengths(records, ENCS, 1)
    assert lengths["L00"] == {"n": 2, "mean": 4.0, "median": 4.0}  # [E1] is stripped
    assert lengths["I10"]["n"] == 1 and lengths["L11"] == {"n": 0, "mean": None, "median": None}
    assert answer_lengths(records, ENCS)["L00"]["n"] == 3
    judged = {records[0]["record_id"]: {"status": "ok"}}
    acc = run_accounting(records, judged)
    assert acc["attempts_by_status"] == {"fresh": 5, "failed": 1}
    assert acc["triples_by_final_status"] == {"fresh": 5} and acc["failed_after_retry"] == []
    assert acc["failure_types"] == {"provider_error": 1}
    assert acc["returned_providers"]["Z.AI"] == 1 and acc["provider_checks"]["mismatch"] == 1
    assert acc["unjudged_fresh"] == 4
