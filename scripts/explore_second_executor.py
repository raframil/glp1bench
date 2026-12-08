"""Exploratory, post-freeze D15 analysis: a second executor from another model family (plan D15).

Compares the second executor (runs/exploratory/second-executor-glm-*, GLM 5.3 Flash via
OpenRouter, arms L00, L10, L01, L11, I10, I11, one repeat, judged by Opus 5.5 via OpenRouter,
effort low, the frozen judge prompt) with GPT-6 Luna on the same 48 primary encounters. Luna is
repeat 1 of the frozen L00-L11 records with their frozen Opus judgments, plus repeat 1 of the
D11 I10/I11 records with their D11 Opus judgments; Luna's two-repeat values are also shown for
reference. I10 is scored as L10 and I11 as L11.

Per executor: the five frozen contrasts plus L00-I10, L10-I10, L01-I11 and L11-I11, on all 48
encounters and on hits and misses (frozen rule: any reference evidence chunk in the frozen top
6). Between executors: GLM minus Luna (repeat 1) of each contrast, paired by encounter. Every
interval is the trajectory bootstrap (10,000 resamples, seed 20261002, percentile 95%).

Reading rule (fixed in the plan before any D15 call; GLM, all 48 encounters):
- "the main pattern held with a second executor": L01-L00 > 0 with an interval excluding 0, and
  the L10-L00 interval includes 0;
- "the decomposition held": L00-I10 > 0 and L10-I10 on hits > 0, both intervals excluding 0;
- otherwise each contrast is described plainly as a difference between executors, and no
  mechanism is claimed.
It never pools with, or replaces, the frozen results. It sends no request to any provider.
Automated evaluation on synthetic cases. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_second_executor.py \
        --run runs/exploratory/second-executor-glm-2026-10-14 \
        --d11-run runs/exploratory/instruction-arms-2026-10-13 \
        --out runs/exploratory/second-executor-glm-2026-10-14/analysis.json
"""
import argparse
import json
import statistics
from collections import Counter
from pathlib import Path

from explore_answer_length import answer_words
from explore_instruction_arms import (
    FROZEN_EFFORT,
    FROZEN_JUDGE,
    NEW_EFFORT,
    NEW_JUDGE,
    cells,
    contrast,
    excludes_zero,
    judgments_file,
    live,
    positive,
    repeat_values,
)
from explore_retrieval_hit import (
    RESAMPLES,
    RUNS,
    SEED,
    cluster_interval,
    evidence_recall,
    primary_encounters,
    read_jsonl,
)
from explore_sensitivity import by_trajectory

from glp1rag.analysis2x2 import CONTRASTS as FROZEN_CONTRASTS

ROOT = Path(__file__).resolve().parents[1]
ARMS = ("L00", "L10", "L01", "L11", "I10", "I11")
L_ARMS, I_ARMS = ARMS[:4], ARMS[4:]
CONTRASTS = {  # name -> weights over arms: the five frozen contrasts, then the D11 four
    **{name: weights for name, (_, weights) in FROZEN_CONTRASTS.items()},
    "L00_minus_I10": {"L00": 1, "I10": -1},
    "L10_minus_I10": {"L10": 1, "I10": -1},
    "L01_minus_I11": {"L01": 1, "I11": -1},
    "L11_minus_I11": {"L11": 1, "I11": -1},
}
MAIN_PATTERN = "the main pattern held with a second executor"
DECOMPOSITION = "the decomposition held"
OTHERWISE = ("each contrast is described plainly as a difference between executors; no "
             "mechanism is claimed")
LABEL = ("EXPLORATORY post-freeze generalization check D15 (AD-020), not pre-registered with "
         "freeze-v1: a second executor (another model family) via OpenRouter, primary judge "
         "only; never pooled with the frozen results; automated evaluation on synthetic cases")


def repeat_cells(values: dict, repeat: int) -> dict:
    """(eid, arm) -> the value of one repeat, where that repeat is scorable."""
    return {k: v[repeat] for k, v in values.items() if repeat in v}


def subsets(encounters, hit: dict) -> dict[str, list[str]]:
    return {"all": list(encounters), "hit": [e for e in encounters if hit.get(e)],
            "miss": [e for e in encounters if not hit.get(e)]}


def executor_block(cell_map: dict, encounters, hit: dict, traj: dict) -> dict:
    out = {}
    for name, es in subsets(encounters, hit).items():
        per_arm = {a: [cell_map[(e, a)] for e in es if (e, a) in cell_map] for a in ARMS}
        out[name] = {
            "n_encounters": len(es),
            "per_arm": {a: {"mean": sum(v) / len(v) if v else None, "n": len(v)}
                        for a, v in per_arm.items()},
            "contrasts": {c: contrast(cell_map, es, w, traj) for c, w in CONTRASTS.items()}}
    return out


def encounter_diffs(cell_map: dict, es, weights: dict) -> dict[str, float]:
    return {e: sum(w * cell_map[(e, a)] for a, w in weights.items()) for e in es
            if all((e, a) in cell_map for a in weights)}


def executor_difference(new: dict, base: dict, es, weights: dict, traj: dict) -> dict | None:
    """Mean over encounters of (new contrast - base contrast), paired by encounter: only
    encounters where both executors have every cell of the contrast."""
    a, b = encounter_diffs(new, es, weights), encounter_diffs(base, es, weights)
    diffs = {e: a[e] - b[e] for e in a if e in b}
    if len(diffs) < 3:
        return None
    return {"estimate": sum(diffs.values()) / len(diffs),
            "ci95_trajectory_bootstrap": cluster_interval(by_trajectory(diffs, traj)),
            "n_encounters": len(diffs),
            "n_trajectories": len({traj[e]["trajectory_id"] for e in diffs})}


def includes_zero(c: dict | None) -> bool:
    return c is not None and not excludes_zero(c)


def reading_rule(block: dict, reference: bool = False) -> dict:
    """The D15 rule, applied mechanically to one executor's block. The rule is fixed for the
    second executor; on Luna (`reference`) only whether its conditions are met is reported."""
    every, hits = block["all"]["contrasts"], block["hit"]["contrasts"]
    main = {"L01_minus_L00_positive_interval_excludes_0": positive(every["L01_minus_L00"]),
            "L10_minus_L00_interval_includes_0": includes_zero(every["L10_minus_L00"])}
    decomposition = {"L00_minus_I10_positive_interval_excludes_0":
                     positive(every["L00_minus_I10"]),
                     "L10_minus_I10_on_hits_positive_interval_excludes_0":
                     positive(hits["L10_minus_I10"])}
    main_held, decomposition_held = all(main.values()), all(decomposition.values())

    def text(held: bool, statement: str) -> str:
        if reference:
            return f"conditions {'met' if held else 'not met'} (reference only, not a reading)"
        return statement if held else OTHERWISE

    return {"main_pattern": {"held": main_held, "conditions": main,
                             "reading": text(main_held, MAIN_PATTERN)},
            "decomposition": {"held": decomposition_held, "conditions": decomposition,
                              "reading": text(decomposition_held, DECOMPOSITION)}}


def analyze(glm_vals: dict, luna_vals: dict, encounters, hit: dict, traj: dict) -> dict:
    """glm_vals / luna_vals: (eid, arm) -> {repeat: acceptable}. GLM and the Luna comparison use
    repeat 1; Luna's mean over both repeats is shown for reference only."""
    glm, luna1, luna2 = repeat_cells(glm_vals, 1), repeat_cells(luna_vals, 1), cells(luna_vals)
    blocks = {"glm": executor_block(glm, encounters, hit, traj),
              "luna_rep1": executor_block(luna1, encounters, hit, traj),
              "luna_two_repeats_reference": executor_block(luna2, encounters, hit, traj)}
    difference = {name: {c: executor_difference(glm, luna1, es, w, traj)
                         for c, w in CONTRASTS.items()}
                  for name, es in subsets(encounters, hit).items()}
    return {"executors": blocks, "executor_difference_glm_minus_luna_rep1": difference,
            "reading_rule": {"glm": reading_rule(blocks["glm"]),
                             "luna_rep1_reference": reading_rule(blocks["luna_rep1"], True)}}


def latest_by_triple(records: list[dict]) -> dict:
    """(eid, arm, repeat) -> the fresh attempt if any, else the last attempt."""
    latest = {}
    for r in records:
        key = (r["encounter_id"], r["arm"], r["repeat_id"])
        if latest.get(key, {}).get("status") != "fresh":
            latest[key] = r
    return latest


def answer_lengths(records: list[dict], encounters, repeat: int | None = None) -> dict:
    """Per arm, the whitespace word count of fresh answers after marker stripping (as D4), on
    the given encounters, for one repeat or all."""
    keep = set(encounters)
    words = {a: [] for a in ARMS}
    for r in records:
        if r["status"] == "fresh" and r["encounter_id"] in keep and r["arm"] in words \
                and (repeat is None or r["repeat_id"] == repeat):
            words[r["arm"]].append(answer_words(r.get("answer")))
    return {a: {"n": len(v), "mean": statistics.fmean(v) if v else None,
                "median": statistics.median(v) if v else None} for a, v in words.items()}


def run_accounting(records: list[dict], judged: dict) -> dict:
    latest = latest_by_triple(records)
    meta = [r.get("openrouter") or {} for r in records]
    return {
        "attempts": len(records),
        "attempts_by_status": dict(Counter(r["status"] for r in records)),
        "triples_by_final_status": dict(Counter(r["status"] for r in latest.values())),
        "failed_after_retry": sorted(r["record_id"] for r in latest.values()
                                     if r["status"] != "fresh"),
        "failure_types": dict(Counter((r.get("error") or {}).get("type") for r in records
                                      if r["status"] != "fresh")),
        "returned_models": dict(Counter(r.get("response_model") for r in records)),
        "returned_providers": dict(Counter(r.get("response_provider") for r in records)),
        "model_checks": dict(Counter(m.get("model_check") for m in meta)),
        "provider_checks": dict(Counter(m.get("provider_check") for m in meta)),
        "price_above_list": sum(1 for m in meta if m.get("price_above_list")),
        "cost_usd": round(sum(r.get("cost_usd") or 0.0 for r in records), 6),
        "judgments_by_status": dict(Counter(j["status"] for j in judged.values())),
        "unjudged_fresh": sum(1 for r in records if r["status"] == "fresh"
                              and r["record_id"] not in judged),
        "judge_returned_models": dict(Counter(j.get("judge_returned_model")
                                              for j in judged.values()))}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--run", required=True, help="the D15 second-executor run directory")
    p.add_argument("--d11-run", default="runs/exploratory/instruction-arms-2026-10-13")
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    encounters = sorted(primary_encounters(refs, traj))
    frozen_records = [r for d in RUNS for r in read_jsonl(ROOT / d / "records.jsonl")]
    frozen_judged = {}
    for d in RUNS:
        frozen_judged.update(live(read_jsonl(ROOT / d / "judgments" / f"{FROZEN_JUDGE}.jsonl"),
                                  FROZEN_JUDGE, FROZEN_EFFORT))
    d11 = ROOT / args.d11_run
    d11_records = [r for r in read_jsonl(d11 / "records.jsonl") if r["arm"] in I_ARMS]
    d11_judged = live(read_jsonl(judgments_file(d11, NEW_JUDGE)), NEW_JUDGE, NEW_EFFORT)
    run = ROOT / args.run
    records = read_jsonl(run / "records.jsonl")
    judged = live(read_jsonl(judgments_file(run, NEW_JUDGE)), NEW_JUDGE, NEW_EFFORT)
    used = [*frozen_judged.values(), *[d11_judged[r["record_id"]] for r in d11_records
                                       if r["record_id"] in d11_judged], *judged.values()]
    hashes = {j["judge_prompt_hash"] for j in used}
    if len(hashes) != 1:
        raise SystemExit(f"judge prompt hashes differ: {hashes}")
    generators = {(r.get("generator_config") or {}).get("model") for r in records}
    if len(generators) != 1:
        raise SystemExit(f"the run mixes executors: {generators}")
    es = set(encounters)
    luna_vals = {**repeat_values([r for r in frozen_records if r["arm"] in L_ARMS],
                                 frozen_judged, refs, es, lambda r: r["arm"]),
                 **repeat_values(d11_records, d11_judged, refs, es, lambda r: r["arm"])}
    glm_vals = repeat_values([r for r in records if r["arm"] in ARMS], judged, refs, es,
                             lambda r: r["arm"])
    hit = {e: v > 0 for e, v in evidence_recall(
        [r for r in frozen_records if r["status"] == "fresh"], refs, encounters).items()}
    luna_records = [r for r in frozen_records if r["arm"] in L_ARMS] + d11_records
    accounting = {
        "glm_run": run_accounting(records, judged),
        "luna_comparison": {
            "frozen_l_arms": "repeat 1 of runs/frozen/final-2026-09-30(+retry1), frozen Opus "
                             "judgments (claude-opus-5-5, effort low)",
            "d11_i_arms": f"repeat 1 of {args.d11_run} I10/I11, D11 Opus judgments "
                          f"({NEW_JUDGE}, effort low)",
            "returned_models_d11_i_arms": dict(Counter(r.get("response_model")
                                                       for r in d11_records)),
            "returned_providers_d11_i_arms": dict(Counter(r.get("response_provider")
                                                          for r in d11_records))},
        "answer_words_per_arm": {
            "glm": answer_lengths(records, encounters, 1),
            "luna_rep1": answer_lengths(luna_records, encounters, 1),
            "luna_all_repeats_reference": answer_lengths(luna_records, encounters)},
        "length_rule": "whitespace words after [E#] marker stripping (as D4); fresh answers on "
                       "the 48 primary encounters"}
    report = {"label": LABEL,
              "executor": {"model": sorted(generators)[0], "run": args.run},
              "judge": {"model": NEW_JUDGE, "effort": NEW_EFFORT, "frozen_model": FROZEN_JUDGE,
                        "prompt_hash": sorted(hashes)},
              "hit_rule": "hit = any reference evidence chunk in the frozen top 6",
              "bootstrap": {"unit": "trajectory", "resamples": RESAMPLES, "seed": SEED},
              "n_encounters": len(encounters),
              "n_hits": sum(1 for e in encounters if hit.get(e)),
              "accounting": accounting,
              **analyze(glm_vals, luna_vals, encounters, hit, traj)}
    path = ROOT / args.out
    path.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(accounting["glm_run"]))
    for ex, block in report["executors"].items():
        for name, res in block.items():
            print(f"== {ex} {name} (n={res['n_encounters']}) " + " ".join(
                f"{a}={v['mean']:.2f}" for a, v in res["per_arm"].items()
                if v["mean"] is not None))
            for c, v in res["contrasts"].items():
                if v:
                    ci = v["ci95_trajectory_bootstrap"]
                    print(f"   {c:16s} {v['estimate']:+.3f} [{ci[0]:+.2f}, {ci[1]:+.2f}] "
                          f"n={v['n_encounters']}")
    print(json.dumps(report["reading_rule"], indent=1))


if __name__ == "__main__":
    main()
