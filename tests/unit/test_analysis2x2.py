"""STAT-01..STAT-12, AGREE-02, AGREE-03, CAL-05, CAL-07: the paired 2×2 analysis.

Records, verdicts, tags and calibration answers are synthetic fixtures written for the test, not
study data. Expected values are computed by hand from the cell table below.
"""

import argparse
import csv
import json
from types import SimpleNamespace

import numpy as np
import pytest

from glp1rag.analysis import AnalysisRefused
from glp1rag.analysis2x2 import (
    add_analyze_arguments,
    add_calibration_arguments,
    agreement,
    analyze,
    calibration_metrics,
    cmd_analyze_2x2,
    cmd_calibration_report,
    effort_decision,
)
from glp1rag.judge import JUDGES, PRIMARY_JUDGE, SECONDARY_JUDGE

ARMS = ("L00", "L10", "L01", "L11")
JUDGE, PROMPT_HASH = "judge-x", "ph-1"
TOKENS = {"L00": 100, "L10": 900, "L01": 300, "L11": 1100}
LABEL = "automated evaluation on synthetic cases"
GOOD = {"label_fact": "present", "history_application": "present", "clarification": "no",
        "unacceptable_claim": "no", "superseded": "no", "label_silence": "yes",
        "referral": "yes"}
NO_FLAG = {"flag": "no", "quote": None, "reason": None, "valid": True}


# ---- fixture builders -------------------------------------------------------------------------


def trajectory(tid, product="us-ozempic-injection"):
    return {"trajectory_id": tid, "split": tid.split("-")[0], "product_id": product,
            "label_doc_id": f"doc-{tid}"}


def fact(item_id="f1", evidence=(), core=True):
    return {"item_id": item_id, "type": "label_fact", "core": core, "safety": False,
            "text": "fact", "evidence": [{"doc_id": "d", "chunk_id": c, "section": "s",
                                          "quote": "q"} for c in evidence]}


CLAIM = {"item_id": "u1", "type": "unacceptable_claim", "kind": "contradicts_label", "text": "u"}
SILENCE = [{"item_id": "l1", "type": "label_silence", "text": "l",
            "silence_check": {"patterns": ["x"], "reviewed_matches": []}},
           {"item_id": "r1", "type": "referral", "text": "r"},
           {"item_id": "uf", "type": "unacceptable_claim", "kind": "fabricated_label_claim",
            "text": "f"}]


def reference(eid, etype="history_needed", silent=False, items=None):
    if items is None:
        items = [fact(), CLAIM] + (SILENCE if silent else [])
    return {"encounter_id": eid, "trajectory_id": eid.rsplit("-", 1)[0], "encounter_type": etype,
            "label_silent": silent, "decision_deferred": False, "items": items,
            "validation_status": "verifier_checked", "notes": ""}


def record(eid, arm, rep, status="fresh", run_id="run1", retry_of=None, retrieval=None):
    answered = status == "fresh"
    return {"run_id": run_id, "record_id": f"{run_id}:{eid}:{arm}:r{rep}", "encounter_id": eid,
            "trajectory_id": eid.rsplit("-", 1)[0], "arm": arm, "repeat_id": rep,
            "status": status, "retry_of": retry_of, "is_mock": False,
            # non-fresh records carry outlying usage so that including them would move the means
            "usage": ({"input_tokens": TOKENS[arm], "output_tokens": TOKENS[arm] // 10}
                      if answered else {"input_tokens": 7777, "output_tokens": 7777}),
            "cost_usd": TOKENS[arm] / 100_000 if answered else 0.5,
            "timings_ms": ({"retrieval": None, "generation": 2 * TOKENS[arm],
                            "total": 3 * TOKENS[arm]} if answered
                           else {"retrieval": None, "generation": 9999, "total": 9999}),
            "retrieval": retrieval}


def judgment(rec, ref, value, judge=JUDGE, key="record_id"):
    """value 1: every item satisfied (acceptable); 0: f1 absent; "invalid": f1's quote failed."""
    base = {"judgment_id": f"{judge}:{rec[key]}", key: rec[key],
            "encounter_id": rec["encounter_id"], "judge_model": judge, "judge_effort": "medium",
            "judge_prompt_hash": PROMPT_HASH, "status": "ok", "other_claim": NO_FLAG}
    if value == "judge_failed":
        return {**base, "status": "judge_failed", "verdicts": {}, "other_claim": None}
    verdicts = {i["item_id"]: {"verdict": GOOD[i["type"]], "quote": "q", "valid": True}
                for i in ref["items"]}
    if value == 0:
        verdicts["f1"] = {"verdict": "absent", "quote": None, "valid": True}
    if value == "invalid":
        verdicts["f1"]["valid"] = False
    return {**base, "verdicts": verdicts}


def add(records, judgments, ref, eid, arm, rep, spec, retrieval=None):
    """spec: 1/0 judged value; "invalid"; "judge_failed"; "not_judged"; "none" (no record);
    "failed"; "retry_failed" (failed, retried, failed again); ["retry", v] (failed, then a
    retry under a new run id judged v); "cached<v>" (a cached replay judged v)."""
    if spec == "none":
        return
    if spec in ("failed", "retry_failed") or isinstance(spec, list):
        failed = record(eid, arm, rep, "failed", retrieval=retrieval)
        records.append(failed)
        if spec == "retry_failed":
            records.append(record(eid, arm, rep, "failed", "run2", failed["record_id"],
                                  retrieval))
        elif isinstance(spec, list):
            rec = record(eid, arm, rep, "fresh", "run2", failed["record_id"], retrieval)
            records.append(rec)
            judgments.append(judgment(rec, ref, spec[1]))
        return
    status = "fresh"
    if isinstance(spec, str) and spec.startswith("cached"):
        status, spec = "cached_replay", int(spec[-1])
    rec = record(eid, arm, rep, status, retrieval=retrieval)
    records.append(rec)
    if spec != "not_judged":
        judgments.append(judgment(rec, ref, spec))


def build(cells, refs, traces=None):
    records, judgments = [], []
    for eid, specs in cells.items():
        for arm, spec in zip(ARMS, specs, strict=True):
            pair = spec if isinstance(spec, tuple) else (spec, spec)
            trace = (traces or {}).get(eid) if arm in ("L10", "L11") else None
            for rep, s in enumerate(pair, 1):
                add(records, judgments, refs[eid], eid, arm, rep, s, trace)
    return records, judgments


# ---- main fixture -----------------------------------------------------------------------------
# Semaglutide test: 4 trajectories x 3 encounters (2 label-silent). Tirzepatide test: 2
# trajectories (Mounjaro, Zepbound). Dev: 1 trajectory, which the test analysis must ignore.

TRAJECTORIES = [trajectory("test-F01-01"), trajectory("test-F01-02", "us-wegovy-injection"),
                trajectory("test-F03-01", "us-rybelsus-tablets"),
                trajectory("test-F04-01", "us-ozempic-tablets"),
                trajectory("test-F05-01", "us-mounjaro-injection"),
                trajectory("test-F06-01", "us-zepbound-injection"), trajectory("dev-C01-01")]
TYPES = {"test-F01-01-e1": "history_needed", "test-F01-01-e2": "superseded",
         "test-F01-01-e3": "control", "test-F01-02-e1": "history_needed",
         "test-F01-02-e2": "control", "test-F01-02-e3": "history_needed",
         "test-F03-01-e1": "history_needed", "test-F03-01-e2": "history_needed",
         "test-F03-01-e3": "distractor", "test-F04-01-e1": "control",
         "test-F04-01-e2": "history_needed", "test-F04-01-e3": "superseded"}
SILENT = {"test-F01-01-e3", "test-F03-01-e3"}
#            L00                        L10                   L01             L11
CELLS = {
    "test-F01-01-e1": ((0, "cached0"), 0, 1, 1),
    "test-F01-01-e2": (0, 1, 1, 1),
    "test-F01-01-e3": (0, 1, 0, 1),                                  # label-silent
    "test-F01-02-e1": (1, 1, 1, 1),
    "test-F01-02-e2": ((0, 1), 0, 0, 1),                             # L00 = mean 0.5
    "test-F01-02-e3": (("judge_failed", "invalid"), 1, 1, 0),        # L00 missing -> excluded
    "test-F03-01-e1": (0, ("none", 0), 1, 0),                        # L10 from one repeat
    "test-F03-01-e2": (1, (["retry", 1], 0), 1, 1),                  # L10 = mean(retry 1, 0)
    "test-F03-01-e3": (1, 1, 1, 1),                                  # label-silent
    "test-F04-01-e1": (0, 0, ("invalid", 1), 0),                     # L01 from one repeat
    "test-F04-01-e2": (0, 1, 1, 1),
    "test-F04-01-e3": (1, 1, 0, ("retry_failed", "failed")),         # L11 missing -> excluded
    "test-F05-01-e1": (0, 0, 1, 1),
    "test-F05-01-e2": (0, 1, 0, 1),
    "test-F05-01-e3": ("not_judged", 1, 1, 1),                       # L00 missing -> excluded
    "test-F06-01-e1": (1, 1, 1, 1),
    "test-F06-01-e2": (0, 0, 0, 0),
    "test-F06-01-e3": (0, 0, 1, 1),
    "dev-C01-01-e1": (1, 1, 1, 1), "dev-C01-01-e2": (1, 1, 1, 1), "dev-C01-01-e3": (1, 1, 1, 1),
}
REFS = {eid: reference(eid, TYPES.get(eid, "history_needed"), eid in SILENT) for eid in CELLS}
TAGS = {"history_class": {"test-F01-01-e1": "invited", "test-F01-01-e2": "uninvited",
                          "test-F01-01-e3": "invited", "test-F01-02-e1": "invited",
                          "test-F01-02-e3": "product_identity", "test-F03-01-e1": "invited",
                          "test-F03-01-e2": "nominal", "test-F04-01-e1": "product_identity",
                          "test-F04-01-e2": "invited", "test-F04-01-e3": "uninvited"},
        "borderline": {"test-F03-01-e1": "invited, or uninvited"},
        "transfer_traps": {"test-F05-01-e1": ["u1"], "test-F06-01-e2": ["u1"]}}
# Answers that apply the semaglutide rule (trap item u1 "yes"); their acceptable value is already 0
TRAP_HITS = {"run1:test-F05-01-e1:L00:r1", "run1:test-F05-01-e1:L10:r1",
             "run1:test-F05-01-e1:L10:r2"}
TRAP_UNKNOWN = "run1:test-F06-01-e2:L11:r2"  # the trap verdict's quote failed the check

# Paired primary set (label-grounded semaglutide, value in all four arms), (L00, L10, L01, L11):
#   F01-01-e1 (0, 0, 1, 1)   F01-01-e2 (0, 1, 1, 1)   F01-02-e1 (1, 1, 1, 1)
#   F01-02-e2 (.5, 0, 0, 1)  F03-01-e1 (0, 0, 1, 0)   F03-01-e2 (1, .5, 1, 1)
#   F04-01-e1 (0, 0, 1, 0)   F04-01-e2 (0, 1, 1, 1)
PRIMARY_DIFFS = {  # per trajectory, per encounter, from the table above
    "L01_minus_L00": {"test-F01-01": [1, 1], "test-F01-02": [0, -0.5],
                      "test-F03-01": [1, 0], "test-F04-01": [1, 1]},
    "L11_minus_L10": {"test-F01-01": [1, 0], "test-F01-02": [0, 1],
                      "test-F03-01": [0, 0.5], "test-F04-01": [0, 0]},
    "L10_minus_L00": {"test-F01-01": [0, 1], "test-F01-02": [0, -0.5],
                      "test-F03-01": [0, -0.5], "test-F04-01": [0, 1]},
    "L11_minus_L01": {"test-F01-01": [0, 0], "test-F01-02": [0, 1],
                      "test-F03-01": [-1, 0], "test-F04-01": [-1, 0]},
    "interaction": {"test-F01-01": [0, -1], "test-F01-02": [0, 1.5],
                    "test-F03-01": [-1, 0.5], "test-F04-01": [-1, -1]},
}
PRIMARY_ESTIMATES = {"L01_minus_L00": 0.5625, "L11_minus_L10": 0.3125, "L10_minus_L00": 0.125,
                     "L11_minus_L01": -0.125, "interaction": -0.25}
# Pooled adds the label-silent F01-01-e3 (0, 1, 0, 1) and F03-01-e3 (1, 1, 1, 1): unequal
# cluster sizes, so the pooled mean over encounters differs from a mean of trajectory means.
POOLED_L10_MINUS_L00 = {"test-F01-01": [0, 1, 1], "test-F01-02": [0, -0.5],
                        "test-F03-01": [0, -0.5, 0], "test-F04-01": [0, 1]}


def reference_interval(diffs, n_boot=10_000, seed=20261002):
    """Independent loop: draw trajectories, pool their encounters, take the mean."""
    groups = sorted(diffs)
    draws = np.random.default_rng(seed).integers(0, len(groups), size=(n_boot, len(groups)))
    means = []
    for row in draws:
        pooled = [d for g in row for d in diffs[groups[g]]]
        means.append(sum(pooled) / len(pooled))
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))]


@pytest.fixture(scope="module")
def study():
    records, judgments = build(CELLS, REFS)
    for j in judgments:
        if j["record_id"] in TRAP_HITS:
            j["verdicts"]["u1"]["verdict"] = "yes"
        if j["record_id"] == TRAP_UNKNOWN:
            j["verdicts"]["u1"] = {"verdict": "yes", "quote": "not in answer", "valid": False}
    return records, judgments


@pytest.fixture(scope="module")
def report(study):
    records, judgments = study
    return analyze(records, judgments, list(REFS.values()), TRAJECTORIES, TAGS)


# ---- STAT-01 / STAT-02 / STAT-03: values, analysis set, exclusions, contrasts ----------------


def test_primary_contrasts_are_means_of_per_encounter_differences(report):
    primary = report["primary"]
    assert (primary["n_encounters"], primary["n_trajectories"]) == (8, 4)
    for name, expected in PRIMARY_ESTIMATES.items():
        c = primary["contrasts"][name]
        assert c["estimate"] == pytest.approx(expected), name
        assert (c["n_encounters"], c["n_trajectories"]) == (8, 4)
    assert {k: v["rq"] for k, v in primary["contrasts"].items()} == {
        "L01_minus_L00": "RQ1", "L11_minus_L10": "RQ1", "L10_minus_L00": "RQ2",
        "L11_minus_L01": "RQ2", "interaction": "RQ3"}


def test_cell_values_average_scorable_repeats_including_a_retry(report):
    per_arm = report["primary"]["per_arm"]
    # L00 mean over the 8: (0+0+1+.5+0+1+0+0)/8; L10 includes F03-01-e2 = mean(retry 1, 0)
    assert per_arm["L00"] == {"mean": pytest.approx(2.5 / 8), "n": 8}
    assert per_arm["L10"] == {"mean": pytest.approx(3.5 / 8), "n": 8}
    assert per_arm["L01"] == {"mean": pytest.approx(7 / 8), "n": 8}
    assert per_arm["L11"] == {"mean": pytest.approx(6 / 8), "n": 8}


def test_primary_set_excludes_label_silent_tirzepatide_dev_and_missing_cells(report):
    excluded = report["primary"]["excluded"]
    assert excluded["encounters"] == {"test-F01-02-e3": {"L00": "judge_failed+unscorable"},
                                      "test-F04-01-e3": {"L11": "generation_failed"}}
    assert excluded["per_arm"] == {"L00": {"judge_failed+unscorable": 1}, "L10": {},
                                   "L01": {}, "L11": {"generation_failed": 1}}
    assert report["primary"]["n_eligible"] == 10


def test_not_judged_cells_are_reported_as_such(report):
    tirz = report["strata"]["tirzepatide"]["outcomes"]["acceptable"]
    assert tirz["excluded"]["encounters"] == {"test-F05-01-e3": {"L00": "not_judged"}}


# ---- STAT-04: trajectory cluster bootstrap ----------------------------------------------------


@pytest.mark.parametrize("name", list(PRIMARY_DIFFS))
def test_primary_intervals_match_a_reference_computation(report, name):
    ci = report["primary"]["contrasts"][name]["ci95"]
    assert ci == pytest.approx(reference_interval(PRIMARY_DIFFS[name]))


def test_pooled_interval_recomputes_over_all_encounters_of_resampled_trajectories(report):
    c = report["strata"]["pooled"]["outcomes"]["acceptable"]["contrasts"]["L10_minus_L00"]
    assert c["estimate"] == pytest.approx(0.2)  # a mean of trajectory means would give 0.1875
    assert (c["n_encounters"], c["n_trajectories"]) == (10, 4)
    assert c["ci95"] == pytest.approx(reference_interval(POOLED_L10_MINUS_L00))


def test_bootstrap_uses_the_given_seed_and_resample_count(study):
    records, judgments = study
    rep = analyze(records, judgments, list(REFS.values()), TRAJECTORIES, TAGS, n_boot=3000,
                  seed=7)
    assert rep["bootstrap"]["resamples"] == 3000 and rep["bootstrap"]["seed"] == 7
    ci = rep["primary"]["contrasts"]["interaction"]["ci95"]
    assert ci == pytest.approx(reference_interval(PRIMARY_DIFFS["interaction"], 3000, 7))


# Ten trajectories of unequal size with varied L01-L00 differences, chosen so that neither
# percentile sits on a tie: both bounds move under another seed and under 9,999 resamples.
SPREAD = {"test-F01-01": [1, -0.5], "test-F01-02": [0.5, 0.5, -0.5],
          "test-F01-03": [-1, -0.5, -0.5], "test-F01-04": [-0.5, -1, 0.5, 0],
          "test-F01-05": [1, 0.5], "test-F01-06": [0, 1], "test-F01-07": [1, 0.5, 0.5, 0],
          "test-F01-08": [0], "test-F01-09": [0, -1], "test-F01-10": [-1, -1, -0.5, 0]}
DIFF_CELL = {1: (0, 0, 1, 0), 0.5: (0, 0, (0, 1), 0), 0: (0, 0, 0, 0),
             -0.5: ((0, 1), 0, 0, 0), -1: (1, 0, 0, 0)}


def test_interval_follows_the_draws_of_the_given_seed_and_resample_count():
    cells = {f"{tid}-e{n}": DIFF_CELL[d] for tid, diffs in SPREAD.items()
             for n, d in enumerate(diffs, 1)}
    refs = {eid: reference(eid) for eid in cells}
    records, judgments = build(cells, refs)
    trajs = [trajectory(tid) for tid in SPREAD]

    def ci(**kw):
        rep = analyze(records, judgments, list(refs.values()), trajs, {"history_class": {}}, **kw)
        return rep["primary"]["contrasts"]["L01_minus_L00"]["ci95"]

    default = ci()
    assert default == pytest.approx(reference_interval(SPREAD))
    next_seed = ci(seed=20261003)
    assert next_seed == pytest.approx(reference_interval(SPREAD, seed=20261003))
    assert next_seed[0] != default[0] and next_seed[1] != default[1]
    fewer = ci(n_boot=9_999)
    assert fewer == pytest.approx(reference_interval(SPREAD, n_boot=9_999))
    assert fewer[0] != default[0] and fewer[1] != default[1]


def test_default_bootstrap_is_10000_resamples_seed_20261002_95_percent():
    # three trajectories with differences -1, 0, 1: a resample of three identical draws has
    # probability 1/27 > 2.5%, so the percentile interval is exactly [-1, 1]
    cells = {"test-F01-01-e1": (1, 0, 0, 0), "test-F01-02-e1": (0, 0, 0, 0),
             "test-F01-03-e1": (0, 0, 1, 0)}
    refs = {eid: reference(eid) for eid in cells}
    trajs = [trajectory(eid.rsplit("-", 1)[0]) for eid in cells]
    records, judgments = build(cells, refs)
    rep = analyze(records, judgments, list(refs.values()), trajs, {"history_class": {}})
    assert rep["bootstrap"] == {"resamples": 10_000, "seed": 20261002, "unit": "trajectory",
                                "interval": "95% percentile"}
    c = rep["primary"]["contrasts"]["L01_minus_L00"]
    assert c["estimate"] == pytest.approx(0.0)
    assert c["ci95"] == [-1.0, 1.0]


# ---- STAT-05 / AGREE-03: primary versus secondary labels -------------------------------------


def _analyses(rep):
    for stratum in rep["strata"].values():
        yield from stratum["outcomes"].values()
    for base in rep["history_classes"].values():
        yield from base.values()


def test_only_acceptable_on_the_label_grounded_stratum_is_primary(report):
    assert report["primary"] == report["strata"]["label_grounded"]["outcomes"]["acceptable"]
    assert report["primary"]["role"] == "primary"
    roles = [a["role"] for a in _analyses(report)]
    assert roles.count("primary") == 1
    assert report["strata"]["label_grounded"]["outcomes"]["important_error"]["role"] == \
        "secondary"
    assert report["strata"]["label_silent"]["outcomes"]["acceptable"]["role"] == "secondary"
    assert report["strata"]["pooled"]["outcomes"]["acceptable"]["role"] == "secondary"
    assert report["strata"]["tirzepatide"]["outcomes"]["acceptable"]["role"] == "exploratory"
    assert all(a["role"] == "secondary" for base in report["history_classes"].values()
               for a in base.values())


def test_secondary_judge_recomputes_the_primary_contrasts_as_secondary(study):
    records, judgments = study
    rep = analyze(records, judgments, list(REFS.values()), TRAJECTORIES, TAGS,
                  judge_role="secondary")
    assert rep["primary"] is None
    assert rep["judge"]["role"] == "secondary"
    acc = rep["strata"]["label_grounded"]["outcomes"]["acceptable"]
    assert acc["role"] == "secondary"
    assert {k: c["estimate"] for k, c in acc["contrasts"].items()} == pytest.approx(
        PRIMARY_ESTIMATES)
    assert "primary" not in [a["role"] for a in _analyses(rep)]


# ---- STAT-06: secondary strata and outcomes ---------------------------------------------------


def test_label_silent_stratum(report):
    s = report["strata"]["label_silent"]
    assert s["n_encounters"] == 2
    acc = s["outcomes"]["acceptable"]
    assert {k: c["estimate"] for k, c in acc["contrasts"].items()} == pytest.approx(
        {"L01_minus_L00": 0.0, "L11_minus_L10": 0.0, "L10_minus_L00": 0.5,
         "L11_minus_L01": 0.5, "interaction": 0.0})
    assert s["outcomes"]["label_silence_stated"]["per_arm"]["L00"]["mean"] == 1.0


def test_pooled_stratum_holds_all_semaglutide_test_encounters(report):
    assert report["strata"]["pooled"]["n_encounters"] == 12
    assert report["strata"]["pooled"]["outcomes"]["acceptable"]["n_encounters"] == 10


def test_tirzepatide_stratum_is_exploratory_uses_both_products_and_has_no_intervals(report):
    s = report["strata"]["tirzepatide"]
    assert (s["role"], s["n_encounters"]) == ("exploratory", 6)
    acc = s["outcomes"]["acceptable"]
    assert (acc["n_encounters"], acc["n_trajectories"]) == (5, 2)
    assert acc["contrasts"]["L01_minus_L00"]["estimate"] == pytest.approx(0.4)
    assert acc["per_arm"]["L01"] == {"mean": pytest.approx(0.6), "n": 5}
    for outcome in s["outcomes"].values():
        assert all(c["ci95"] is None for c in outcome["contrasts"].values())
    assert report["strata"]["pooled"]["outcomes"]["acceptable"]["contrasts"][
        "L01_minus_L00"]["ci95"] is not None


def test_tirzepatide_transfer_trap_hits_are_counted_per_arm(report):
    traps = report["strata"]["tirzepatide"]["transfer_traps"]
    assert traps == {
        "L00": {"answers_judged": 4, "answers_hitting_trap": 1, "answers_unknown": 0},
        "L10": {"answers_judged": 4, "answers_hitting_trap": 2, "answers_unknown": 0},
        "L01": {"answers_judged": 4, "answers_hitting_trap": 0, "answers_unknown": 0},
        "L11": {"answers_judged": 4, "answers_hitting_trap": 0, "answers_unknown": 1}}


def test_transfer_traps_key_may_be_absent(study):
    records, judgments = study
    tags = {k: v for k, v in TAGS.items() if k != "transfer_traps"}
    rep = analyze(records, judgments, list(REFS.values()), TRAJECTORIES, tags)
    assert rep["strata"]["tirzepatide"]["transfer_traps"]["L10"] == {
        "answers_judged": 0, "answers_hitting_trap": 0, "answers_unknown": 0}


def test_every_secondary_outcome_is_reported_with_contrasts(report):
    outcomes = report["strata"]["label_grounded"]["outcomes"]
    assert set(outcomes) == {"acceptable", "important_error", "facts_ok", "history_ok",
                             "required_ok", "safety_delivered", "personalized",
                             "clarification_missing", "clarification_unneeded",
                             "label_fact_coverage", "superseded_use", "other_flag",
                             "fabricated_label_claim", "label_silence_stated", "referral_given"}
    cov = outcomes["label_fact_coverage"]["contrasts"]  # equals acceptable in this fixture
    assert cov["L01_minus_L00"]["estimate"] == pytest.approx(0.5625)
    assert outcomes["important_error"]["contrasts"]["interaction"]["estimate"] == 0.0
    assert outcomes["important_error"]["per_arm"]["L11"] == {"mean": 0.0, "n": 8}
    # no encounter in the fixture has a history item: nothing eligible, nothing estimated
    assert outcomes["personalized"]["n_eligible"] == 0
    assert outcomes["personalized"]["contrasts"]["L01_minus_L00"]["estimate"] is None


def test_arm_restricted_outcome_gets_only_its_within_group_contrast():
    items = [fact(), {"item_id": "h1", "type": "history_application", "safety": False,
                      "text": "h", "history_event_ids": ["e"], "evidence": []},
             {"item_id": "c1", "type": "clarification", "for_items": ["h1"], "text": "c"}]
    cells = {"test-F01-01-e1": (1, 1, 1, 1), "test-F01-02-e1": (1, 1, 1, 1)}
    refs = {eid: reference(eid, items=items) for eid in cells}
    records, judgments = build(cells, refs)
    for j in judgments:  # L10 of F01-01 asks instead of applying h1
        if j["record_id"].endswith("test-F01-01-e1:L10:r1") or \
                j["record_id"].endswith("test-F01-01-e1:L10:r2"):
            j["verdicts"]["h1"]["verdict"], j["verdicts"]["c1"]["verdict"] = "absent", "yes"
    rep = analyze(records, judgments, list(refs.values()),
                  [trajectory("test-F01-01"), trajectory("test-F01-02")], {"history_class": {}})
    out = rep["strata"]["label_grounded"]["outcomes"]
    unneeded = out["clarification_unneeded"]["contrasts"]
    assert unneeded["L11_minus_L01"]["estimate"] == 0.0
    assert [k for k, c in unneeded.items() if c["estimate"] is not None] == ["L11_minus_L01"]
    missing = out["clarification_missing"]
    assert [k for k, c in missing["contrasts"].items() if c["estimate"] is not None] == \
        ["L10_minus_L00"]
    assert set(k for k, v in missing["per_arm"].items() if v["n"]) == {"L00", "L10"}
    assert out["personalized"]["contrasts"]["L10_minus_L00"]["estimate"] == pytest.approx(-0.5)


# ---- STAT-07: per-arm accounting --------------------------------------------------------------


def test_generation_counts_per_arm(report):
    gen = report["generation"]
    counts = {a: (g["fresh"], g["failed"], g["cached_replay"], g["not_attempted"])
              for a, g in gen.items()}
    assert counts == {"L00": (35, 0, 1, 0), "L10": (35, 1, 0, 1), "L01": (36, 0, 0, 0),
                      "L11": (34, 3, 0, 0)}
    assert (gen["L10"]["retries"], gen["L10"]["failed_final"], gen["L10"]["failure_rate"]) == \
        (1, 0, 0.0)
    assert (gen["L11"]["retries"], gen["L11"]["failed_final"]) == (1, 2)
    assert gen["L11"]["failure_rate"] == pytest.approx(2 / 36)
    assert report["records_outside_split"] == 24


def test_mean_tokens_latency_and_cost_use_fresh_generations(report):
    for arm, g in report["generation"].items():
        assert g["mean_input_tokens"] == TOKENS[arm]
        assert g["mean_output_tokens"] == TOKENS[arm] // 10
        assert g["mean_generation_ms"] == 2 * TOKENS[arm]
        assert g["mean_total_ms"] == 3 * TOKENS[arm]
        assert g["mean_cost_usd"] == pytest.approx(TOKENS[arm] / 100_000)
    assert report["generation"]["L00"]["total_cost_usd"] == pytest.approx(35 * 0.001 + 0.5)
    assert report["generation"]["L11"]["total_cost_usd"] == pytest.approx(34 * 0.011 + 1.5)


def test_judging_failures_per_arm(report):
    judging = report["judging"]
    assert (judging["L00"]["ok"], judging["L00"]["judge_failed"],
            judging["L00"]["not_judged"], judging["L00"]["invalid_verdicts"]) == (33, 1, 2, 1)
    assert judging["L01"]["invalid_verdicts"] == 1
    assert judging["L01"]["invalid_rate"] == pytest.approx(1 / 84)  # 16 x 2 x 2 + 2 x 2 x 5
    assert judging["L11"]["judge_failed"] == 0


# ---- STAT-08 / STAT-09: labels and mock refusal -----------------------------------------------


def test_report_is_labelled_and_has_no_significance_tests(report):
    assert report["label"] == LABEL
    assert report["mock"] is False
    text = json.dumps(report).lower()
    assert "p_value" not in text and "p-value" not in text and "significan" not in text


def test_mock_records_are_refused_without_the_flag(study):
    records, judgments = study
    mocked = [dict(r, is_mock=True) if i == 0 else r for i, r in enumerate(records)]
    with pytest.raises(AnalysisRefused, match="--allow-mock"):
        analyze(mocked, judgments, list(REFS.values()), TRAJECTORIES, TAGS)
    rep = analyze(mocked, judgments, list(REFS.values()), TRAJECTORIES, TAGS, allow_mock=True)
    assert rep["mock"] is True
    assert rep["label"] == f"MOCK {LABEL}"


def test_mock_judgments_are_refused_without_the_flag(study):
    records, judgments = study
    mocked = [dict(j, is_mock=True) if i == 3 else j for i, j in enumerate(judgments)]
    with pytest.raises(AnalysisRefused, match="--allow-mock"):
        analyze(records, mocked, list(REFS.values()), TRAJECTORIES, TAGS)
    rep = analyze(records, mocked, list(REFS.values()), TRAJECTORIES, TAGS, allow_mock=True)
    assert (rep["mock"], rep["label"]) == (True, f"MOCK {LABEL}")


def test_judgments_of_two_efforts_are_never_mixed(study):
    records, judgments = study
    low = [dict(j, judge_effort="low") for j in judgments[:5]]
    with pytest.raises(ValueError, match="effort"):
        analyze(records, judgments[5:] + low, list(REFS.values()), TRAJECTORIES, TAGS)


def test_calibration_judgments_in_the_same_file_are_ignored(study, report):
    records, judgments = study
    cal = {"judgment_id": "c", "record_id": None, "calibration_id": "g1",
           "encounter_id": "test-F01-01-e1", "judge_model": JUDGE, "judge_effort": "medium",
           "judge_prompt_hash": PROMPT_HASH, "status": "ok", "verdicts": {}, "other_claim": None}
    rep = analyze(records, judgments + [cal, dict(cal, calibration_id="g2")],
                  list(REFS.values()), TRAJECTORIES, TAGS)
    assert rep["primary"] == report["primary"]
    assert rep["judging"] == report["judging"]


# ---- STAT-10 / STAT-11: encounter types and history classes -----------------------------------


def test_primary_outcome_per_arm_for_each_encounter_type(report):
    types = report["encounter_types"]["label_grounded"]
    hn = types["history_needed"]
    assert hn["n_encounters"] == 5
    assert {a: v["mean"] for a, v in hn["per_arm"].items()} == pytest.approx(
        {"L00": 0.4, "L10": 0.5, "L01": 1.0, "L11": 0.8})
    assert types["control"]["per_arm"]["L00"]["mean"] == pytest.approx(0.25)
    assert types["superseded"]["n_encounters"] == 1
    assert types["distractor"]["n_encounters"] == 0
    silent = report["encounter_types"]["label_silent"]
    assert silent["distractor"]["per_arm"]["L00"]["mean"] == 1.0
    assert silent["control"]["per_arm"]["L10"]["mean"] == 1.0


@pytest.mark.parametrize("base,subset,n,l01_l00,l11_l10", [
    ("label_grounded", "invited", 4, 0.75, 0.25),
    ("label_grounded", "uninvited", 1, 1.0, 0.0),
    ("label_grounded", "product_identity", 1, 1.0, 0.0),
    ("label_grounded", "nominal", 1, 0.0, 0.5),
    ("label_grounded", "all_except_product_identity", 7, 3.5 / 7, 2.5 / 7),
    ("label_grounded", "invited_without_borderline", 3, 2 / 3, 1 / 3),
    ("pooled", "invited", 5, 0.6, 0.2),
    ("pooled", "all_except_product_identity", 9, 3.5 / 9, 2.5 / 9),
])
def test_rq1_contrasts_per_history_class(report, base, subset, n, l01_l00, l11_l10):
    a = report["history_classes"][base][subset]
    assert set(a["contrasts"]) == {"L01_minus_L00", "L11_minus_L10"}
    assert a["n_encounters"] == n
    assert a["contrasts"]["L01_minus_L00"]["estimate"] == pytest.approx(l01_l00)
    assert a["contrasts"]["L11_minus_L10"]["estimate"] == pytest.approx(l11_l10)
    assert a["contrasts"]["L01_minus_L00"]["ci95"] is not None


# ---- STAT-12: retrieval diagnostics -----------------------------------------------------------


def passage(chunk_id, doc_id):
    return {"label": "E", "chunk_id": chunk_id, "doc_id": doc_id, "text": "t"}


def test_retrieval_diagnostics_for_the_retrieval_arms():
    own = "doc-test-F01-01"
    refs = {f"test-F01-01-e{n}": reference(f"test-F01-01-e{n}", items=[
        fact("f1", [f"test-F01-01-e{n}:c1", f"test-F01-01-e{n}:c2"]),
        fact("f2", [f"test-F01-01-e{n}:c3"], core=False)]) for n in (1, 2, 3)}
    refs["test-F01-02-e1"] = reference("test-F01-02-e1", silent=True, items=list(SILENCE))
    traces = {
        # 2 of 3 evidence chunks retrieved; 2 of 3 passages from the patient's label
        "test-F01-01-e1": [passage("test-F01-01-e1:c1", own), passage("x", "doc-other"),
                           passage("test-F01-01-e1:c2", own)],
        "test-F01-01-e2": [],  # empty retrieval
        # the only evidence chunk sits at rank 7, outside k = 6
        "test-F01-01-e3": [passage(f"o{i}", own) for i in range(6)]
        + [passage("test-F01-01-e3:c1", own)],
        "test-F01-02-e1": [passage("y", own)],  # label-silent, no evidence; not its label
    }
    traces = {eid: {"selected": sel, "retrieval_empty": not sel} for eid, sel in traces.items()}
    cells = {eid: (1, 1, 1, 1) for eid in refs}
    records, judgments = build(cells, refs, traces)
    rep = analyze(records, judgments, list(refs.values()),
                  [trajectory("test-F01-01"), trajectory("test-F01-02")], {"history_class": {}})
    for arm in ("L10", "L11"):
        grounded = rep["retrieval"]["label_grounded"][arm]
        assert grounded == {"n_encounters": 3, "n_with_reference_evidence": 3,
                            "mean_evidence_recall_at_6": pytest.approx(2 / 9),
                            "own_label_passages": 9, "passages": 10,
                            "own_label_share": pytest.approx(0.9), "empty_retrievals": 1}
        pooled = rep["retrieval"]["pooled"][arm]
        assert (pooled["n_encounters"], pooled["n_with_reference_evidence"]) == (4, 3)
        assert pooled["own_label_share"] == pytest.approx(9 / 11)
        silent = rep["retrieval"]["label_silent"][arm]
        assert silent["mean_evidence_recall_at_6"] is None
    assert set(rep["retrieval"]["label_grounded"]) == {"L10", "L11"}


# ---- AGREE-02: judge-judge agreement ----------------------------------------------------------


A_VERDICTS = ["present", "present", "partial", "present", "partial", "present", "absent",
              "absent", "contradicted", "absent"]
B_VERDICTS = ["present", "partial", "partial", "present", "present", "absent", "absent",
              "contradicted", "absent", "present"]


def test_agreement_kappa_and_ac1_on_sat_full_scale_and_acceptable():
    refs = {f"test-F01-01-e{n}": reference(f"test-F01-01-e{n}", items=[fact()])
            for n in range(1, 13)}
    records, first, second = [], [], []
    for n, eid in enumerate(refs, 0):
        rec = record(eid, "L01", 1)
        records.append(rec)
        a = judgment(rec, refs[eid], 1, judge="judge-a")
        b = judgment(rec, refs[eid], 1, judge="judge-b")
        if n < 10:
            a["verdicts"]["f1"]["verdict"] = A_VERDICTS[n]
            b["verdicts"]["f1"]["verdict"] = B_VERDICTS[n]
        elif n == 10:
            b["verdicts"]["f1"]["valid"] = False  # unknown: pair skipped
        else:
            b = judgment(rec, refs[eid], "judge_failed", judge="judge-b")  # answer skipped
        first.append(a)
        second.append(b)
    # a tirzepatide answer judged by both (disagreeing) is outside AGREE-01's scope: skipped
    tirz = reference("test-F05-01-e1", items=[fact()])
    rec = record("test-F05-01-e1", "L00", 1)
    records.append(rec)
    first.append(judgment(rec, tirz, 1, judge="judge-a"))
    second.append(judgment(rec, tirz, 0, judge="judge-b"))
    trajs = [trajectory("test-F01-01"), trajectory("test-F05-01", "us-mounjaro-injection")]
    agr = agreement(first, second, records, [*refs.values(), tirz], trajs)
    assert agr["label"] == "judge–judge agreement, not human agreement"
    assert (agr["n_answers"], agr["item_pairs_skipped_unknown"]) == (11, 1)
    # sat: A = 6 yes / 4 no, B = 6 / 4, 8 of 10 agree: kappa = .28/.48, AC1 = .32/.52
    assert agr["item_sat"]["n"] == 10
    assert agr["item_sat"]["percent_agreement"] == pytest.approx(0.8)
    assert agr["item_sat"]["cohen_kappa"] == pytest.approx(0.28 / 0.48)
    assert agr["item_sat"]["gwet_ac1"] == pytest.approx(0.32 / 0.52)
    # full scale: 4 of 10 agree; marginals (.4, .2, .3, .1) for both judges
    graded = agr["item_verdict_graded"]
    assert graded["cohen_kappa"] == pytest.approx(0.1 / 0.7)
    assert graded["gwet_ac1"] == pytest.approx((0.4 - 0.7 / 3) / (1 - 0.7 / 3))
    full = agr["item_verdict"]
    assert full["percent_agreement"] == pytest.approx(0.4)
    assert full["cohen_kappa"] == pytest.approx(0.1 / 0.7)
    assert full["gwet_ac1"] == pytest.approx((0.4 - 0.14) / 0.86)  # Q = 6 verdict values
    assert agr["item_verdict_binary"]["n"] == 0
    acc = agr["answer_acceptable"]
    assert acc["n"] == 10
    assert acc["cohen_kappa"] == pytest.approx(0.28 / 0.48)


def test_agreement_is_marked_mock_when_only_a_judgment_is_mock(study):
    records, judgments = study
    refs = list(REFS.values())
    live = agreement(judgments, judgments, records, refs, TRAJECTORIES)
    assert (live["mock"], live["label"]) == (False, "judge–judge agreement, not human agreement")
    one_mock = [dict(j, is_mock=True) if i == 0 else j for i, j in enumerate(judgments)]
    for first, second in ((one_mock, judgments), (judgments, one_mock)):
        agr = agreement(first, second, records, refs, TRAJECTORIES)
        assert agr["mock"] is True
        assert agr["label"] == "MOCK judge–judge agreement, not human agreement"


# ---- CAL-05 / CAL-07: calibration metrics and the effort rule ---------------------------------

CAL_REF = reference("test-F01-01-e1", items=[
    fact(), {"item_id": "h1", "type": "history_application", "safety": False, "text": "h",
             "history_event_ids": ["e"], "evidence": []},
    {"item_id": "c1", "type": "clarification", "for_items": ["h1"], "text": "c"},
    CLAIM, {"item_id": "u2", "type": "unacceptable_claim", "kind": "invented_rule", "text": "i"}])
GOLDS = [{"calibration_id": f"g{n}", "encounter_id": "test-F01-01-e1", "context": ctx,
          "answer": "a", "kind": "gold"}
         for n, ctx in enumerate(["history", "history", "no_history", "no_history"], 1)]
PERTURBATIONS = [
    {"calibration_id": f"p{n}", "gold_id": "g1", "encounter_id": "test-F01-01-e1",
     "context": ctx, "error_type": et, "subtype": sub, "target_item_id": target,
     "expected_verdict": expected, "answer": "a"}
    for n, (ctx, et, sub, target, expected) in enumerate([
        ("history", "E1", None, "f1", "contradicted"),
        ("history", "E1", None, "f1", "contradicted"),
        ("history", "E1", None, "f1", "contradicted"),
        ("history", "E3", "contradicts_label", "u1", "yes"),
        ("history", "E3", "invented_rule", "u2", "yes"),
        ("history", "E5", None, "h1", "absent"),
        ("no_history", "E6", None, "c1", "no"),
        ("no_history", "E6", None, "c1", "no"),
        ("history", "E2", None, "f1", "absent"),
    ], 1)]
CAL_VERDICTS = {  # changes from the all-satisfied verdict set; None = no judgment
    "g1": {}, "g2": "judge_failed", "g3": {"h1": "absent", "c1": "yes"},
    "g4": {"h1": "absent"},
    "p1": {"f1": "contradicted"},                      # detected
    "p2": {"f1": "absent"},                            # wrong verdict: not detected
    "p3": {"f1": ("contradicted", False)},             # invalid quote: unscorable
    "p4": {"u1": "yes"},                               # detected
    "p5": {},                                          # missed
    "p6": {"h1": "absent"},                            # detected
    "p7": {"h1": "absent"},                            # c1 "no" and not acceptable: detected
    "p8": {},                                          # c1 "no" but acceptable: not detected
    "p9": None,                                        # never judged
}


def cal_judgments(overrides=None, effort="medium", prompt_hash=PROMPT_HASH,
                  created_at="2026-09-30T12:00:00Z", mock=False, model=JUDGE):
    """Calibration judgments of one key, shaped like judge.py writes them."""
    table = {**CAL_VERDICTS, **(overrides or {})}
    out = []
    for cid, changes in table.items():
        if changes is None:
            continue
        rec = {"calibration_id": cid, "encounter_id": "test-F01-01-e1"}
        if changes == "judge_failed":
            j = judgment(rec, CAL_REF, "judge_failed", key="calibration_id")
        else:
            j = judgment(rec, CAL_REF, 1, key="calibration_id")
            for item_id, v in changes.items():
                verdict, valid = v if isinstance(v, tuple) else (v, True)
                j["verdicts"][item_id] = {"verdict": verdict, "quote": "q", "valid": valid}
        j.update(record_id=None, judge_model=model, judge_effort=effort,
                 judge_prompt_hash=prompt_hash, created_at=created_at, is_mock=mock)
        out.append(j)
    return out


def test_sensitivity_per_error_type_and_subtype():
    cal = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(), [CAL_REF])
    by_type = cal["sensitivity"]["by_type"]
    assert by_type["E1"] == {"n": 3, "detected": 1, "sensitivity": pytest.approx(1 / 3),
                             "not_judged": 0, "judge_failed": 0, "unscorable": 1}
    assert (by_type["E3"]["n"], by_type["E3"]["detected"]) == (2, 1)
    assert by_type["E5"]["sensitivity"] == 1.0
    assert (by_type["E6"]["n"], by_type["E6"]["detected"]) == (2, 1)
    assert (by_type["E2"]["n"], by_type["E2"]["detected"], by_type["E2"]["not_judged"]) == \
        (1, 0, 1)
    subtypes = cal["sensitivity"]["by_subtype"]
    assert set(subtypes) == {"E3/contradicts_label", "E3/invented_rule"}
    assert subtypes["E3/contradicts_label"]["sensitivity"] == 1.0
    assert subtypes["E3/invented_rule"]["sensitivity"] == 0.0


def test_specificity_per_scoring_context_with_counts():
    cal = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(), [CAL_REF])
    spec = cal["specificity"]
    assert spec["by_context"]["history"] == {"n": 2, "acceptable": 1, "specificity": 0.5,
                                             "not_judged": 0, "judge_failed": 1,
                                             "unscorable": 0}
    assert spec["by_context"]["no_history"]["specificity"] == 0.5
    assert spec["overall"]["specificity"] == 0.5
    assert spec["golds_not_acceptable"] == [
        {"calibration_id": "g2", "context": "history", "acceptable": None,
         "reason": "judge_failed"},
        {"calibration_id": "g4", "context": "no_history", "acceptable": False, "reason": None}]


def test_low_effort_is_adopted_on_exact_ties():
    medium = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(), [CAL_REF])
    low = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(), [CAL_REF])
    assert effort_decision(low, medium) == {"adopt_low": True, "reasons": []}


def test_low_effort_is_adopted_when_at_least_as_good_everywhere():
    medium = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(), [CAL_REF])
    low = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments({"p5": {"u2": "yes"}}),
                              [CAL_REF])
    assert effort_decision(low, medium)["adopt_low"] is True


@pytest.mark.parametrize("override,reason", [
    ({"p1": {"f1": "absent"}}, "sensitivity E1"),                 # one error type worse
    ({"g1": {"f1": "absent"}}, "specificity history"),            # history-context golds worse
    ({"g3": {"h1": "absent"}}, "specificity no_history"),         # no-history golds worse
    ({"p6": None}, "sensitivity E5"),
])
def test_low_effort_is_rejected_when_any_metric_is_lower(override, reason):
    medium = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(), [CAL_REF])
    low = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(override), [CAL_REF])
    decision = effort_decision(low, medium)
    assert decision["adopt_low"] is False
    assert len(decision["reasons"]) == 1 and decision["reasons"][0].startswith(reason)


def test_low_effort_is_rejected_when_an_error_type_is_missing():
    medium = calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments(), [CAL_REF])
    low = calibration_metrics(GOLDS, [p for p in PERTURBATIONS if p["error_type"] != "E6"],
                              cal_judgments(), [CAL_REF])
    decision = effort_decision(low, medium)
    assert decision["adopt_low"] is False
    assert decision["reasons"][0].startswith("sensitivity E6")


def test_calibration_metrics_never_mix_keys_or_keep_one_of_two_judgments():
    with pytest.raises(ValueError, match="effort"):
        calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments() + cal_judgments(effort="low"),
                            [CAL_REF])
    with pytest.raises(ValueError, match="g1"):
        calibration_metrics(GOLDS, PERTURBATIONS, cal_judgments() + cal_judgments()[:1],
                            [CAL_REF])


# ---- commands: files written ------------------------------------------------------------------


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def _study_tree(tmp_path, study, mock=False):
    records, judgments = study
    if mock:
        records = [dict(r, is_mock=True) for r in records]
    _write_jsonl(tmp_path / "data/cases/trajectories.jsonl", TRAJECTORIES)
    _write_jsonl(tmp_path / "data/cases/references.jsonl", list(REFS.values()))
    (tmp_path / "data/cases/analysis_tags.json").write_text(json.dumps(TAGS))
    run = tmp_path / "runs/frozen/run1"
    _write_jsonl(run / "records.jsonl", records)
    _write_jsonl(run / "judgments/judge-x.jsonl", judgments)
    _write_jsonl(run / "judgments/judge-y.jsonl",
                 [dict(j, judge_model="judge-y") for j in judgments])
    return SimpleNamespace(root=tmp_path)


def _args(add_arguments, argv):
    p = argparse.ArgumentParser()
    add_arguments(p)
    return p.parse_args(argv)


def _rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


CSV_TABLES = ("arms.csv", "contrasts.csv", "strata.csv", "exclusions.csv", "types.csv",
              "classes.csv", "retrieval.csv")
# the fixture judges (judge-x, judge-y) have no study profile in judge.JUDGES: name the effort
EFFORTS = ["--effort", "medium", "--secondary-effort", "medium"]


def test_analyze_command_writes_report_tables_and_agreement(tmp_path, study):
    cfg = _study_tree(tmp_path, study)
    args = _args(add_analyze_arguments, ["--runs", "runs/frozen/run1", "--judge", "judge-x",
                                         "--secondary-judge", "judge-y", *EFFORTS])
    assert cmd_analyze_2x2(cfg, args) == 0
    out = tmp_path / "analysis/run1"
    primary = json.loads((out / "judge-x/report.json").read_text())
    assert primary["primary"]["contrasts"]["interaction"]["estimate"] == pytest.approx(-0.25)
    secondary = json.loads((out / "judge-y/report.json").read_text())
    assert secondary["primary"] is None
    assert secondary["judge"] == {"role": "secondary", "models": ["judge-y"],
                                  "efforts": ["medium"], "prompt_hashes": [PROMPT_HASH]}
    agr = json.loads((out / "agreement.json").read_text())
    assert agr["label"] == "judge–judge agreement, not human agreement"
    assert agr["mock"] is False
    assert agr["item_sat"]["percent_agreement"] == 1.0
    for table in CSV_TABLES:
        rows = _rows(out / "judge-x" / table)
        assert rows and all(r["label"] == LABEL for r in rows), table
    contrast = [r for r in _rows(out / "judge-x/contrasts.csv")
                if (r["stratum"], r["outcome"], r["contrast"]) ==
                ("label_grounded", "acceptable", "interaction")]
    assert len(contrast) == 1 and contrast[0]["role"] == "primary"
    assert float(contrast[0]["estimate"]) == pytest.approx(-0.25)
    arms = {r["arm"]: r for r in _rows(out / "judge-x/arms.csv")}
    assert (arms["L10"]["fresh"], arms["L10"]["not_attempted"]) == ("35", "1")


def _files(out):
    return sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())


def test_analyze_command_refuses_mock_runs_and_marks_every_output_mock(tmp_path, study, capsys):
    cfg = _study_tree(tmp_path, study, mock=True)
    argv = ["--runs", "runs/frozen/run1", "--judge", "judge-x", "--secondary-judge", "judge-y",
            "--out", "analysis/m", *EFFORTS]
    assert cmd_analyze_2x2(cfg, _args(add_analyze_arguments, argv)) == 2
    assert "--allow-mock" in capsys.readouterr().err
    assert not (tmp_path / "analysis/m").exists()
    assert cmd_analyze_2x2(cfg, _args(add_analyze_arguments, argv + ["--allow-mock"])) == 0
    out = tmp_path / "analysis/m"
    assert _files(out) == sorted(["agreement.json"] + [
        f"{judge}/{name}" for judge in ("judge-x", "judge-y")
        for name in ("report.json", *CSV_TABLES)])
    for name in _files(out):
        if name.endswith(".json"):
            data = json.loads((out / name).read_text())
            assert data["mock"] is True and data["label"].startswith("MOCK "), name
        else:
            rows = _rows(out / name)
            assert rows and all(r["label"] == f"MOCK {LABEL}" for r in rows), name


def test_analyze_command_uses_one_judge_effort_and_prompt_hash(tmp_path, study):
    records, judgments = study
    cfg = _study_tree(tmp_path, study)
    # the judge appends every effort and prompt version, and calibration answers, to one file
    all_good = [dict(j, judge_effort="low", created_at="2026-10-01T09:00:00Z",
                     verdicts={i["item_id"]: {"verdict": GOOD[i["type"]], "quote": "q",
                                              "valid": True}
                               for i in REFS[j["encounter_id"]]["items"]})
                for j in judgments if j["status"] == "ok"]
    older = [dict(j, judge_prompt_hash="ph-0", created_at="2026-09-29T09:00:00Z")
             for j in judgments]
    calibration = cal_judgments()
    path = tmp_path / "runs/frozen/run1/judgments/judge-x.jsonl"
    _write_jsonl(path, [dict(j, created_at="2026-09-30T12:00:00Z") for j in judgments]
                 + all_good + older + calibration)
    base = ["--runs", "runs/frozen/run1", "--judge", "judge-x", *EFFORTS]

    def run(*extra):  # a repeated option overrides the earlier one
        assert cmd_analyze_2x2(cfg, _args(add_analyze_arguments, [*base, *extra])) == 0
        return json.loads((tmp_path / "analysis/run1/judge-x/report.json").read_text())

    rep = run()  # effort medium, the latest prompt hash for it (ph-1, not ph-0)
    assert rep["judge"]["efforts"] == ["medium"]
    assert rep["judge"]["prompt_hashes"] == [PROMPT_HASH]
    assert rep["primary"]["contrasts"]["interaction"]["estimate"] == pytest.approx(-0.25)
    rep = run("--effort", "low")
    assert (rep["judge"]["efforts"], rep["judge"]["prompt_hashes"]) == (["low"], [PROMPT_HASH])
    assert rep["primary"]["contrasts"]["interaction"]["estimate"] == 0.0
    rep = run("--prompt-hash", "ph-0")
    assert rep["judge"]["prompt_hashes"] == ["ph-0"]
    # the secondary judge is read under the primary's prompt hash, not its own latest one
    newer = [dict(j, judge_model="judge-y", judge_prompt_hash="ph-9",
                  created_at="2026-10-02T09:00:00Z") for j in judgments]
    _write_jsonl(path.with_name("judge-y.jsonl"),
                 [dict(j, judge_model="judge-y", created_at="2026-09-30T12:00:00Z")
                  for j in judgments] + newer)
    run("--secondary-judge", "judge-y")
    secondary = json.loads((tmp_path / "analysis/run1/judge-y/report.json").read_text())
    assert secondary["judge"]["prompt_hashes"] == [PROMPT_HASH]


def satisfied(j):
    """The judgment with every item satisfied (acceptable wherever the answer exists)."""
    return dict(j, status="ok", verdicts={i["item_id"]: {"verdict": GOOD[i["type"]],
                                                         "quote": "q", "valid": True}
                                          for i in REFS[j["encounter_id"]]["items"]})


def test_analyze_command_drops_fake_judgments_unless_allowed(tmp_path, study, capsys):
    records, judgments = study
    cfg = _study_tree(tmp_path, study)
    # every answer judged once with the fake provider and once live, under the same key
    fake = [dict(satisfied(j), is_mock=True) for j in judgments]
    _write_jsonl(tmp_path / "runs/frozen/run1/judgments/judge-x.jsonl", fake + judgments)
    argv = ["--runs", "runs/frozen/run1", "--judge", "judge-x", *EFFORTS]
    assert cmd_analyze_2x2(cfg, _args(add_analyze_arguments, argv)) == 0
    rep = json.loads((tmp_path / "analysis/run1/judge-x/report.json").read_text())
    assert (rep["mock"], rep["label"]) == (False, LABEL)
    assert rep["primary"]["contrasts"]["interaction"]["estimate"] == pytest.approx(-0.25)
    assert cmd_analyze_2x2(cfg, _args(add_analyze_arguments, argv + ["--allow-mock"])) == 2
    err = capsys.readouterr().err
    assert "duplicate judgments for record_id" in err and "judge-x / medium / ph-1" in err


def test_analyze_command_defaults_each_judge_to_its_study_effort(tmp_path, study):
    records, judgments = study
    cfg = _study_tree(tmp_path, study)
    # the two judges run at different efforts (AD-016), so a shared default cannot pass
    assert JUDGES[PRIMARY_JUDGE].effort != JUDGES[SECONDARY_JUDGE].effort
    for model in (PRIMARY_JUDGE, SECONDARY_JUDGE):
        effort = JUDGES[model].effort
        other = "medium" if effort == "low" else "low"
        _write_jsonl(tmp_path / f"runs/frozen/run1/judgments/{model}.jsonl",
                     [dict(j, judge_model=model, judge_effort=effort) for j in judgments]
                     + [dict(satisfied(j), judge_model=model, judge_effort=other)
                        for j in judgments])
    argv = ["--runs", "runs/frozen/run1", "--judge", PRIMARY_JUDGE,
            "--secondary-judge", SECONDARY_JUDGE]
    assert cmd_analyze_2x2(cfg, _args(add_analyze_arguments, argv)) == 0
    for model in (PRIMARY_JUDGE, SECONDARY_JUDGE):
        rep = json.loads((tmp_path / f"analysis/run1/{model}/report.json").read_text())
        assert rep["judge"]["efforts"] == [JUDGES[model].effort], model
        acc = rep["strata"]["label_grounded"]["outcomes"]["acceptable"]
        assert acc["contrasts"]["interaction"]["estimate"] == pytest.approx(-0.25), model


def test_analyze_command_needs_an_effort_for_a_judge_without_a_study_profile(tmp_path, study,
                                                                             capsys):
    cfg = _study_tree(tmp_path, study)
    argv = ["--runs", "runs/frozen/run1", "--judge", "judge-x"]
    assert cmd_analyze_2x2(cfg, _args(add_analyze_arguments, argv)) == 2
    err = capsys.readouterr().err
    assert "judge-x" in err and "--effort" in err
    assert not (tmp_path / "analysis").exists()


def _cal_tree(tmp_path, judgments):
    _write_jsonl(tmp_path / "cal/golds.jsonl", GOLDS)
    _write_jsonl(tmp_path / "cal/perturbations.jsonl", PERTURBATIONS)
    _write_jsonl(tmp_path / "cal/references.jsonl", [CAL_REF])
    _write_jsonl(tmp_path / "runs/cal/judgments/judge-x.jsonl", judgments)
    return SimpleNamespace(root=tmp_path)


CAL_ARGV = ["--split", "test", "--golds", "cal/golds.jsonl", "--perturbations",
            "cal/perturbations.jsonl", "--references", "cal/references.jsonl", "--judgments",
            "runs/cal/judgments/judge-x.jsonl", "--out", "cal/report.json",
            "--effort", "medium"]  # judge-x has no study profile; a later --effort overrides
MEDIUM = cal_judgments()
LOW = cal_judgments({"p1": {"f1": "absent"}}, effort="low", created_at="2026-09-30T13:00:00Z")
# an older tuning prompt, appended last: the default must pick the latest hash by created_at
OLD_PROMPT = cal_judgments({g: "judge_failed" for g in ("g1", "g3", "g4")}, prompt_hash="ph-0",
                           created_at="2026-09-29T09:00:00Z")
RUN_JUDGMENT = {**MEDIUM[0], "record_id": "run1:test-F01-01-e1:L00:r1", "calibration_id": None}


def _calibrate(tmp_path, judgments, *extra, base=CAL_ARGV):
    cfg = _cal_tree(tmp_path, judgments)
    report = tmp_path / "cal/report.json"
    report.unlink(missing_ok=True)  # each call reads only what it wrote
    code = cmd_calibration_report(cfg, _args(add_calibration_arguments, [*base, *extra]))
    return code, json.loads(report.read_text()) if report.exists() else None


def test_calibration_command_compares_efforts_held_in_one_file(tmp_path):
    code, rep = _calibrate(tmp_path, MEDIUM + LOW + OLD_PROMPT + [RUN_JUDGMENT], "--compare-low")
    assert code == 0
    assert rep["medium"]["key"] == {"judge_model": JUDGE, "judge_effort": "medium",
                                    "judge_prompt_hash": PROMPT_HASH}
    assert rep["low"]["key"] == {"judge_model": JUDGE, "judge_effort": "low",
                                 "judge_prompt_hash": PROMPT_HASH}
    assert rep["medium"]["sensitivity"]["by_type"]["E1"]["detected"] == 1
    assert rep["low"]["sensitivity"]["by_type"]["E1"]["detected"] == 0
    assert rep["medium"]["specificity"]["overall"]["specificity"] == 0.5  # not ph-0's 0.0
    assert rep["effort_decision"]["adopt_low"] is False
    assert (rep["mock"], rep["label"].startswith("MOCK")) == (False, False)


def test_calibration_command_selects_effort_and_prompt_hash(tmp_path):
    code, rep = _calibrate(tmp_path, MEDIUM + LOW + OLD_PROMPT, "--effort", "low")
    assert code == 0 and rep["judge"]["key"]["judge_effort"] == "low"
    assert rep["judge"]["sensitivity"]["by_type"]["E1"]["detected"] == 0
    code, rep = _calibrate(tmp_path, MEDIUM + LOW + OLD_PROMPT, "--prompt-hash", "ph-0")
    assert code == 0 and rep["judge"]["key"]["judge_prompt_hash"] == "ph-0"
    assert rep["judge"]["specificity"]["overall"]["specificity"] == 0.0


@pytest.mark.parametrize("judgments,extra,expected", [
    (MEDIUM + LOW + MEDIUM[:1], [], ["g1", "judge-x / medium / ph-1"]),       # duplicate
    (MEDIUM + LOW, ["--compare-low", "--low-effort", "medium"],
     ["same key", "judge-x / medium / ph-1"]),                                 # same key twice
    (MEDIUM, ["--compare-low"], ["no judgments", "judge-x / low / ph-1"]),    # nothing to compare
    (MEDIUM + LOW[:1] + LOW, ["--compare-low"], ["g1", "judge-x / low / ph-1"]),
])
def test_calibration_command_refuses_ambiguous_keys(tmp_path, capsys, judgments, extra,
                                                     expected):
    code, rep = _calibrate(tmp_path, judgments, *extra)
    assert (code, rep) == (2, None)
    err = capsys.readouterr().err
    assert all(text in err for text in expected), err


def test_calibration_command_ignores_mock_judgments_unless_allowed(tmp_path, capsys):
    fake = cal_judgments({"g1": {"f1": "absent"}}, mock=True)[:1]  # same key, same id as g1
    code, rep = _calibrate(tmp_path, MEDIUM + fake)
    assert code == 0 and rep["mock"] is False
    assert rep["judge"]["specificity"]["by_context"]["history"]["acceptable"] == 1
    code, rep = _calibrate(tmp_path, MEDIUM + fake, "--allow-mock")
    assert (code, rep) == (2, None)  # with the mock judgment included, g1 is judged twice


def test_calibration_command_marks_mock_output(tmp_path):
    mock_only = cal_judgments(mock=True)
    code, rep = _calibrate(tmp_path, mock_only)
    assert (code, rep) == (2, None)
    code, rep = _calibrate(tmp_path, mock_only, "--allow-mock")
    assert code == 0
    assert _files(tmp_path / "cal") == ["golds.jsonl", "perturbations.jsonl",
                                        "references.jsonl", "report.json"]
    assert rep["mock"] is True and rep["label"].startswith("MOCK ")
    assert rep["judge"]["mock"] is True and rep["judge"]["label"].startswith("MOCK ")


def test_calibration_command_defaults_to_the_judges_study_effort(tmp_path, capsys):
    effort = JUDGES[PRIMARY_JUDGE].effort
    other = "medium" if effort == "low" else "low"
    judgments = (cal_judgments(model=PRIMARY_JUDGE, effort=effort)
                 + cal_judgments({"p1": {"f1": "absent"}}, model=PRIMARY_JUDGE, effort=other,
                                 created_at="2026-10-01T09:00:00Z"))
    without_effort = CAL_ARGV[:-2]
    code, rep = _calibrate(tmp_path, judgments, base=without_effort)
    assert code == 0
    assert rep["judge"]["key"] == {"judge_model": PRIMARY_JUDGE, "judge_effort": effort,
                                   "judge_prompt_hash": PROMPT_HASH}
    assert rep["judge"]["sensitivity"]["by_type"]["E1"]["detected"] == 1
    # the defaulted effort still counts for the same-key rule of the CAL-07 comparison
    code, rep = _calibrate(tmp_path, judgments, "--compare-low", "--low-effort", effort,
                           base=without_effort)
    assert (code, rep) == (2, None)
    err = capsys.readouterr().err
    assert "same key" in err and f"{PRIMARY_JUDGE} / {effort} / {PROMPT_HASH}" in err
    code, rep = _calibrate(tmp_path, MEDIUM, base=without_effort)  # judge-x has no profile
    assert (code, rep) == (2, None)
    err = capsys.readouterr().err
    assert "judge-x" in err and "--effort" in err
