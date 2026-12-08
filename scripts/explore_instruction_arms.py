"""Exploratory, post-freeze D11 analysis: same instruction, no passages (plan D11; AD-020).

Compares arms I10 and I11 (runs/exploratory/instruction-arms-*, generated and judged through
OpenRouter) with the 2x2 arms on the 48 label-grounded semaglutide test encounters, under the
primary judge (Claude Opus 5.5, effort low, the frozen judge prompt). I10 is scored as L10 and
I11 as L11. Encounter-arm values are means over scorable repeats; a contrast is the mean
per-encounter difference with the trajectory bootstrap of the oracle analysis (10,000
resamples, seed 20261002, percentile 95%). Hit/miss is the frozen rule (any reference evidence
chunk in the frozen top 6).

Drift rule (fixed in the plan before any run). Drift is flagged if any holds:
- an anchor arm's mean acceptability differs from its frozen arm by more than 0.15;
- the anchor agrees with frozen repeat 1 in fewer than 75% of cells (checked per arm, the unit
  of the frozen 83-88% repeat agreement; the overall share is also reported);
- Opus's re-judging of 48 frozen answers matches its frozen item verdicts on satisfaction in
  fewer than 95% of items.
The comparators are the frozen arms; if drift is flagged, the anchors replace them.
It sends no request to any provider. Automated evaluation on synthetic cases. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_instruction_arms.py \
        --run runs/exploratory/instruction-arms-2026-10-13 \
        --rejudge runs/exploratory/rejudge-frozen-2026-10-13 \
        --out runs/exploratory/instruction-arms-2026-10-13/analysis.json
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from explore_judge_calibration import item_agreement
from explore_retrieval_hit import (
    RUNS,
    cluster_interval,
    evidence_recall,
    primary_encounters,
    read_jsonl,
)
from explore_sensitivity import by_trajectory

from glp1rag.scoring import score

ROOT = Path(__file__).resolve().parents[1]
FROZEN_JUDGE, FROZEN_EFFORT = "claude-opus-5-5", "low"
NEW_JUDGE, NEW_EFFORT = "anthropic/claude-opus-5.5", "low"
SCORED_AS = {"L00": "L00", "L10": "L10", "L01": "L01", "L11": "L11", "I10": "L10", "I11": "L11"}
ANCHORS = ("L00", "L10", "L01", "L11")
MEAN_DIFF_MAX, CELL_AGREEMENT_MIN, ITEM_AGREEMENT_MIN = 0.15, 0.75, 0.95
CONTRASTS = {  # name -> weights over arms; "L.." are the comparators (frozen, or anchors)
    "I10_minus_L10": {"I10": 1, "L10": -1},
    "L00_minus_I10": {"L00": 1, "I10": -1},
    "L10_minus_I10": {"L10": 1, "I10": -1},
    "I11_minus_L11": {"I11": 1, "L11": -1},
    "L01_minus_I11": {"L01": 1, "I11": -1},
    "L11_minus_I11": {"L11": 1, "I11": -1},
}
LABEL = ("EXPLORATORY post-freeze diagnostic D11 (AD-020), not pre-registered with freeze-v1: "
         "same instruction without passages; new arms and anchors generated and judged via "
         "OpenRouter; primary judge only; automated evaluation on synthetic cases")


def judgments_file(run: Path, model: str) -> Path:
    return run / "judgments" / f"{model.replace('/', '__')}.jsonl"


def live(judgments: list[dict], model: str, effort: str) -> dict[str, dict]:
    return {j["record_id"]: j for j in judgments if j.get("record_id")
            and j["judge_model"] == model and j["judge_effort"] == effort
            and not j.get("is_mock")}


def repeat_values(records, judged, refs, encounters, arm_key) -> dict:
    """(eid, arm_key(record)) -> {repeat: acceptable} over fresh, judged, scorable answers."""
    out = defaultdict(dict)
    for r in records:
        j = judged.get(r["record_id"])
        if r["status"] != "fresh" or r["encounter_id"] not in encounters or not j \
                or j["status"] != "ok":
            continue
        s = score(refs[r["encounter_id"]], SCORED_AS[r["arm"]], j["verdicts"],
                  j.get("other_claim"))["acceptable"]
        if s is not None:
            out[(r["encounter_id"], arm_key(r))][r["repeat_id"]] = float(s)
    return out


def cells(values: dict) -> dict:
    return {k: sum(v.values()) / len(v) for k, v in values.items() if v}


def agreement(a: dict, b: dict, keys) -> dict:
    pairs = [(a[k], b[k]) for k in keys if k in a and k in b]
    n = len(pairs)
    return {"n": n, "agreement": sum(x == y for x, y in pairs) / n if n else None}


def drift(frozen_vals: dict, anchor_vals: dict, encounters, rejudge: dict | None) -> dict:
    out = {"per_arm": {}, "flags": []}
    frozen_cells, anchor_cells = cells(frozen_vals), cells(anchor_vals)
    overall = []
    for arm in ANCHORS:
        es = [e for e in encounters if (e, arm) in frozen_cells and (e, arm) in anchor_cells]
        f_mean = sum(frozen_cells[(e, arm)] for e in es) / len(es) if es else None
        a_mean = sum(anchor_cells[(e, arm)] for e in es) / len(es) if es else None
        rep1_f = {e: frozen_vals[(e, arm)].get(1) for e in encounters if (e, arm) in frozen_vals}
        rep1_a = {e: anchor_vals[(e, arm)].get(1) for e in encounters if (e, arm) in anchor_vals}
        rep2_f = {e: frozen_vals[(e, arm)].get(2) for e in encounters if (e, arm) in frozen_vals}
        rep1_f = {e: v for e, v in rep1_f.items() if v is not None}
        rep1_a = {e: v for e, v in rep1_a.items() if v is not None}
        rep2_f = {e: v for e, v in rep2_f.items() if v is not None}
        agree = agreement(rep1_a, rep1_f, encounters)
        overall += [(rep1_a[e], rep1_f[e]) for e in encounters if e in rep1_a and e in rep1_f]
        diff = None if f_mean is None else a_mean - f_mean
        out["per_arm"][arm] = {"n_encounters": len(es), "frozen_mean": f_mean,
                               "anchor_mean": a_mean, "anchor_minus_frozen": diff,
                               "anchor_vs_frozen_rep1": agree,
                               "frozen_rep1_vs_rep2": agreement(rep1_f, rep2_f, encounters)}
        if diff is None or abs(diff) > MEAN_DIFF_MAX:
            out["flags"].append(f"{arm}: anchor mean differs by {diff}")
        if agree["agreement"] is None or agree["agreement"] < CELL_AGREEMENT_MIN:
            out["flags"].append(f"{arm}: anchor agrees with frozen repeat 1 in "
                                f"{agree['agreement']} of cells")
    out["anchor_vs_frozen_rep1_overall"] = {
        "n": len(overall),
        "agreement": sum(x == y for x, y in overall) / len(overall) if overall else None}
    out["opus_rejudge"] = rejudge
    if rejudge is None or rejudge["sat_agreement"] is None \
            or rejudge["sat_agreement"] < ITEM_AGREEMENT_MIN:
        out["flags"].append(f"Opus re-judging item sat agreement "
                            f"{None if rejudge is None else rejudge['sat_agreement']}")
    out["drift"] = bool(out["flags"])
    out["rule"] = (f"drift if an anchor arm mean differs from frozen by > {MEAN_DIFF_MAX}, or an "
                   f"anchor arm agrees with frozen repeat 1 in < {CELL_AGREEMENT_MIN} of cells, "
                   f"or the Opus re-judging matches frozen item satisfaction in < "
                   f"{ITEM_AGREEMENT_MIN} of items")
    return out


def contrast(cell_map: dict, es: list[str], weights: dict, traj: dict) -> dict | None:
    diffs = {e: sum(w * cell_map[(e, a)] for a, w in weights.items()) for e in es
             if all((e, a) in cell_map for a in weights)}
    if len(diffs) < 3:
        return None
    return {"estimate": sum(diffs.values()) / len(diffs),
            "ci95_trajectory_bootstrap": cluster_interval(by_trajectory(diffs, traj)),
            "n_encounters": len(diffs),
            "n_trajectories": len({traj[e]["trajectory_id"] for e in diffs})}


def excludes_zero(c: dict | None) -> bool:
    ci = (c or {}).get("ci95_trajectory_bootstrap")
    return ci is not None and (ci[0] > 0 or ci[1] < 0)


def positive(c: dict | None) -> bool:
    return bool(c) and c["estimate"] > 0 and excludes_zero(c)


def reading_misses(passages_c: dict | None, instruction_c: dict | None) -> str:
    """passages_c: I - L (passages removed, instruction kept); instruction_c: L00/L01 - I."""
    if excludes_zero(passages_c) and excludes_zero(instruction_c):
        return "both drove it"
    if positive(passages_c) and not excludes_zero(instruction_c):
        return "off-target passages drove the loss"
    if positive(instruction_c) and not excludes_zero(passages_c):
        return "the grounding instruction drove it"
    return "not separable at this sample size"


def reading_hits(c: dict | None) -> str:
    if positive(c):
        return "relevant passages helped with the instruction held fixed"
    return "no evidence that relevant passages helped with the instruction held fixed"


def analyze(frozen_vals, anchor_vals, inst_vals, encounters, hit, traj, rejudge) -> dict:
    d = drift(frozen_vals, anchor_vals, encounters, rejudge)
    comparator = "anchors" if d["drift"] else "frozen"
    base = cells(anchor_vals if d["drift"] else frozen_vals)
    cell_map = {**base, **cells(inst_vals)}
    subsets = {"all": list(encounters), "miss": [e for e in encounters if not hit.get(e)],
               "hit": [e for e in encounters if hit.get(e)]}
    results = {}
    for name, es in subsets.items():
        arms = ("L00", "L10", "L01", "L11", "I10", "I11")
        per_arm = {a: [cell_map[(e, a)] for e in es if (e, a) in cell_map] for a in arms}
        results[name] = {
            "n_encounters": len(es),
            "per_arm": {a: {"mean": sum(v) / len(v) if v else None, "n": len(v)}
                        for a, v in per_arm.items()},
            "contrasts": {c: contrast(cell_map, es, w, traj) for c, w in CONTRASTS.items()}}
    miss, hits = results["miss"]["contrasts"], results["hit"]["contrasts"]
    return {"comparator": comparator, "drift": d, "subsets": results, "reading": {
        "misses_without_history": reading_misses(miss["I10_minus_L10"], miss["L00_minus_I10"]),
        "misses_with_history": reading_misses(miss["I11_minus_L11"], miss["L01_minus_I11"]),
        "hits": reading_hits(hits["L10_minus_I10"]),
        "hits_with_history": reading_hits(hits["L11_minus_I11"])}}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--run", required=True, help="the instruction-arms run directory")
    p.add_argument("--rejudge", required=True, help="directory of the Opus re-judging")
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    encounters = set(primary_encounters(refs, traj))
    run = ROOT / args.run
    frozen_records = [r for d in RUNS for r in read_jsonl(ROOT / d / "records.jsonl")]
    frozen_judged = {}
    for d in RUNS:
        frozen_judged.update(live(read_jsonl(ROOT / d / "judgments" / f"{FROZEN_JUDGE}.jsonl"),
                                  FROZEN_JUDGE, FROZEN_EFFORT))
    records = read_jsonl(run / "records.jsonl")
    judged = live(read_jsonl(judgments_file(run, NEW_JUDGE)), NEW_JUDGE, NEW_EFFORT)
    hashes = {j["judge_prompt_hash"] for j in [*frozen_judged.values(), *judged.values()]}
    if len(hashes) != 1:
        raise SystemExit(f"judge prompt hashes differ: {hashes}")
    rejudged = live(read_jsonl(judgments_file(ROOT / args.rejudge, NEW_JUDGE)), NEW_JUDGE,
                    NEW_EFFORT)
    rejudge = item_agreement(list(rejudged.values()), list(frozen_judged.values()), refs) \
        if rejudged else None
    frozen_vals = repeat_values(frozen_records, frozen_judged, refs, encounters,
                                lambda r: r["arm"])
    anchor_vals = repeat_values([r for r in records if r["arm"] in ANCHORS], judged, refs,
                                encounters, lambda r: r["arm"])
    inst_vals = repeat_values([r for r in records if r["arm"] in ("I10", "I11")], judged, refs,
                              encounters, lambda r: r["arm"])
    hit = {e: v > 0 for e, v in evidence_recall(
        [r for r in frozen_records if r["status"] == "fresh"], refs, encounters).items()}
    latest = {}
    for r in records:
        key = (r["encounter_id"], r["arm"], r["repeat_id"])
        if latest.get(key, {}).get("status") != "fresh":
            latest[key] = r
    accounting = {
        "attempts_by_status": dict(Counter(r["status"] for r in records)),
        "triples_by_final_status": dict(Counter(r["status"] for r in latest.values())),
        "judgments_by_status": dict(Counter(j["status"] for j in judged.values())),
        "unjudged_fresh": sum(1 for r in records if r["status"] == "fresh"
                              and r["record_id"] not in judged),
        "judge_modes": dict(Counter(j.get("openrouter_mode") for j in judged.values())),
        "returned_models": dict(Counter(r.get("response_model") for r in records)),
        "judge_returned_models": dict(Counter(j.get("judge_returned_model")
                                              for j in judged.values()))}
    report = {"label": LABEL, "judge": {"model": NEW_JUDGE, "effort": NEW_EFFORT,
                                        "frozen_model": FROZEN_JUDGE,
                                        "prompt_hash": sorted(hashes)},
              "hit_rule": "hit = any reference evidence chunk in the frozen top 6",
              "bootstrap": {"unit": "trajectory", "resamples": 10000, "seed": 20261002},
              "accounting": accounting,
              **analyze(frozen_vals, anchor_vals, inst_vals, sorted(encounters), hit, traj,
                        rejudge)}
    path = ROOT / args.out
    path.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(accounting))
    print(f"drift: {report['drift']['drift']} {report['drift']['flags']}; comparator "
          f"{report['comparator']}")
    for name, res in report["subsets"].items():
        print(f"== {name} (n={res['n_encounters']}) " + " ".join(
            f"{a}={v['mean']:.2f}" for a, v in res["per_arm"].items() if v["mean"] is not None))
        for c, v in res["contrasts"].items():
            if v:
                ci = v["ci95_trajectory_bootstrap"]
                print(f"   {c:16s} {v['estimate']:+.3f} [{ci[0]:+.2f}, {ci[1]:+.2f}] "
                      f"n={v['n_encounters']}")
    print(json.dumps(report["reading"], indent=1))


if __name__ == "__main__":
    main()
