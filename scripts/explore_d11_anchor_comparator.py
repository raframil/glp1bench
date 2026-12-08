"""Exploratory, post hoc D11-S: the same-day anchors as comparators (plan D11-S, 2026-10-14).

The pre-specified D11 analysis (scripts/explore_instruction_arms.py) compares the instruction
arms I10 and I11 with the frozen L00-L11 arms, because the drift anchors flagged no drift. The
methods re-review of 2026-10-14 recomputed the D11 contrasts with the anchors as comparators:
L00, L10, L01 and L11 regenerated on 13 October 2026 through the same route (OpenRouter) and on
the same day as I10/I11, one repeat each, judged by the primary judge (Claude Opus 5.5 via
OpenRouter, effort low, the frozen judge prompt). This script commits that sensitivity. It is
post hoc (written after the reviewer saw the numbers), and the pre-specified comparator (frozen
arms) stays primary; both are reported side by side.

Variants, all on the 48 primary encounters and on hits (26) and misses (22) by the frozen rule:
- frozen_comparator: frozen arms (mean of 2 repeats) and I arms (mean of 2 repeats); this is the
  pre-specified D11 analysis and must reproduce its committed analysis.json;
- anchor_comparator: anchors (1 repeat) and I arms (mean of 2 repeats);
- anchor_comparator_i_rep1: anchors and I arms repeat 1 only (like for like: one repeat each);
- luna_rep1 / luna_rep2: frozen repeat k with I-arm repeat k (repeat 1 is the D15 comparator).
Per variant: the five frozen contrasts (glp1rag.analysis2x2) and the four D11 contrasts, with the
trajectory bootstrap (10,000 resamples, seed 20261002, percentile 95%), encounter-paired. With
--glm-run, also the executor difference GLM (repeat 1) minus each variant, paired by encounter.
It sends no request to any provider. Automated evaluation on synthetic cases. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_d11_anchor_comparator.py \
        --run runs/exploratory/instruction-arms-2026-10-13 \
        --glm-run runs/exploratory/second-executor-glm-2026-10-14 \
        --out runs/exploratory/instruction-arms-2026-10-13/anchor_comparator.json
"""
import argparse
import json
from pathlib import Path

from explore_instruction_arms import (
    ANCHORS,
    FROZEN_EFFORT,
    FROZEN_JUDGE,
    NEW_EFFORT,
    NEW_JUDGE,
    cells,
    judgments_file,
    live,
    repeat_values,
)
from explore_retrieval_hit import (
    RESAMPLES,
    RUNS,
    SEED,
    evidence_recall,
    primary_encounters,
    read_jsonl,
)
from explore_second_executor import (
    ARMS,
    CONTRASTS,
    executor_block,
    executor_difference,
    repeat_cells,
    subsets,
)

ROOT = Path(__file__).resolve().parents[1]
I_ARMS = ("I10", "I11")
PRIMARY = "frozen_comparator"
VARIANTS = {
    PRIMARY: "pre-specified D11: frozen arms (2 repeats) vs I arms (2 repeats)",
    "anchor_comparator": "same-day anchors (1 repeat) vs I arms (2 repeats)",
    "anchor_comparator_i_rep1": "same-day anchors (1 repeat) vs I arms repeat 1",
    "luna_rep1": "frozen repeat 1 vs I arms repeat 1 (the D15 comparator)",
    "luna_rep2": "frozen repeat 2 vs I arms repeat 2",
}
FOCUS = (  # (subset, contrast): the components named in the paper and in the review
    ("all", "L00_minus_I10"), ("all", "L01_minus_I11"), ("hit", "L10_minus_I10"),
    ("hit", "L11_minus_I11"), ("miss", "L10_minus_I10"), ("miss", "L11_minus_I11"),
    ("all", "interaction"), ("all", "L01_minus_L00"))
LABEL = ("EXPLORATORY post hoc sensitivity D11-S (after the 2026-10-14 methods re-review): D11 "
         "contrasts with the same-day anchors as comparators; the pre-specified D11 comparator "
         "(frozen arms) stays primary; primary judge only; automated evaluation on synthetic "
         "cases")


def variant_cells(frozen_vals: dict, anchor_vals: dict, inst_vals: dict) -> dict[str, dict]:
    """name -> {(eid, arm): value}. *_vals: (eid, arm) -> {repeat: acceptable}."""
    anchors = repeat_cells(anchor_vals, 1)
    return {
        PRIMARY: {**cells(frozen_vals), **cells(inst_vals)},
        "anchor_comparator": {**anchors, **cells(inst_vals)},
        "anchor_comparator_i_rep1": {**anchors, **repeat_cells(inst_vals, 1)},
        "luna_rep1": {**repeat_cells(frozen_vals, 1), **repeat_cells(inst_vals, 1)},
        "luna_rep2": {**repeat_cells(frozen_vals, 2), **repeat_cells(inst_vals, 2)},
    }


def mean_shift(blocks: dict, name: str) -> dict:
    """Per subset and L arm: the variant's mean minus the frozen comparator's mean."""
    out = {}
    for subset, res in blocks[name].items():
        base = blocks[PRIMARY][subset]["per_arm"]
        out[subset] = {a: (res["per_arm"][a]["mean"] - base[a]["mean"])
                       if res["per_arm"][a]["mean"] is not None and base[a]["mean"] is not None
                       else None for a in ARMS[:4]}
    return out


def summary(blocks: dict) -> list[dict]:
    rows = []
    for subset, name in FOCUS:
        row = {"subset": subset, "contrast": name}
        for variant, block in blocks.items():
            c = block[subset]["contrasts"][name]
            row[variant] = None if c is None else {
                "estimate": c["estimate"], "ci95": c["ci95_trajectory_bootstrap"],
                "n_encounters": c["n_encounters"]}
        rows.append(row)
    return rows


def analyze(frozen_vals: dict, anchor_vals: dict, inst_vals: dict, encounters, hit: dict,
            traj: dict, glm_vals: dict | None = None) -> dict:
    maps = variant_cells(frozen_vals, anchor_vals, inst_vals)
    blocks = {name: executor_block(m, encounters, hit, traj) for name, m in maps.items()}
    out = {"variants": {name: {"description": VARIANTS[name], "subsets": blocks[name]}
                        for name in maps},
           "anchor_minus_frozen_means": mean_shift(blocks, "anchor_comparator"),
           "summary": summary(blocks)}
    if glm_vals is not None:
        glm = repeat_cells(glm_vals, 1)
        out["executor_difference_glm_rep1_minus"] = {
            name: {s: {c: executor_difference(glm, m, es, w, traj) for c, w in CONTRASTS.items()}
                   for s, es in subsets(encounters, hit).items()}
            for name, m in maps.items()}
    return out


def same(a: dict | None, b: dict | None) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a["estimate"] - b["estimate"]) < 1e-12 and all(
        abs(x - y) < 1e-12 for x, y in zip(a["ci95_trajectory_bootstrap"],
                                          b["ci95_trajectory_bootstrap"], strict=True))


def reproduction(result: dict, d11: dict, d15: dict | None) -> dict:
    """Checks that the pre-specified variant equals the committed D11 contrasts and that
    luna_rep1 equals the committed D15 Luna repeat-1 contrasts."""
    blocks = {n: v["subsets"] for n, v in result["variants"].items()}
    d11_ok = all(same(blocks[PRIMARY][s]["contrasts"][c], v)
                 for s, res in d11["subsets"].items() for c, v in res["contrasts"].items()
                 if c in CONTRASTS)
    out = {"frozen_comparator_equals_d11_analysis": d11_ok}
    if d15 is not None:
        luna = d15["executors"]["luna_rep1"]
        out["luna_rep1_equals_d15_analysis"] = all(
            same(blocks["luna_rep1"][s]["contrasts"][c], v)
            for s, res in luna.items() for c, v in res["contrasts"].items())
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--run", default="runs/exploratory/instruction-arms-2026-10-13")
    p.add_argument("--glm-run", default="runs/exploratory/second-executor-glm-2026-10-14")
    p.add_argument("--out",
                   default="runs/exploratory/instruction-arms-2026-10-13/anchor_comparator.json")
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    encounters = sorted(primary_encounters(refs, traj))
    es = set(encounters)
    frozen_records = [r for d in RUNS for r in read_jsonl(ROOT / d / "records.jsonl")]
    frozen_judged = {}
    for d in RUNS:
        frozen_judged.update(live(read_jsonl(ROOT / d / "judgments" / f"{FROZEN_JUDGE}.jsonl"),
                                  FROZEN_JUDGE, FROZEN_EFFORT))
    run = ROOT / args.run
    records = read_jsonl(run / "records.jsonl")
    judged = live(read_jsonl(judgments_file(run, NEW_JUDGE)), NEW_JUDGE, NEW_EFFORT)
    by_arm = lambda r: r["arm"]  # noqa: E731
    frozen_vals = repeat_values([r for r in frozen_records if r["arm"] in ANCHORS],
                                frozen_judged, refs, es, by_arm)
    anchor_vals = repeat_values([r for r in records if r["arm"] in ANCHORS], judged, refs, es,
                                by_arm)
    inst_vals = repeat_values([r for r in records if r["arm"] in I_ARMS], judged, refs, es,
                              by_arm)
    glm_vals, d15 = None, None
    if args.glm_run:
        glm = ROOT / args.glm_run
        glm_judged = live(read_jsonl(judgments_file(glm, NEW_JUDGE)), NEW_JUDGE, NEW_EFFORT)
        glm_vals = repeat_values(read_jsonl(glm / "records.jsonl"), glm_judged, refs, es,
                                 by_arm)
        d15 = json.loads((glm / "analysis.json").read_text())
    hashes = {j["judge_prompt_hash"] for j in [*frozen_judged.values(), *judged.values()]}
    if len(hashes) != 1:
        raise SystemExit(f"judge prompt hashes differ: {hashes}")
    hit = {e: v > 0 for e, v in evidence_recall(
        [r for r in frozen_records if r["status"] == "fresh"], refs, encounters).items()}
    result = analyze(frozen_vals, anchor_vals, inst_vals, encounters, hit, traj, glm_vals)
    report = {"label": LABEL,
              "plan": ".specs/features/post-freeze-diagnostics/plan.md, D11-S",
              "judge": {"model": NEW_JUDGE, "effort": NEW_EFFORT, "frozen_model": FROZEN_JUDGE,
                        "prompt_hash": sorted(hashes)},
              "hit_rule": "hit = any reference evidence chunk in the frozen top 6",
              "bootstrap": {"unit": "trajectory", "resamples": RESAMPLES, "seed": SEED},
              "n_encounters": len(encounters),
              "n_hits": sum(1 for e in encounters if hit.get(e)),
              "reproduction": reproduction(
                  result, json.loads((run / "analysis.json").read_text()), d15),
              **result}
    (ROOT / args.out).write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["reproduction"]))
    for row in report["summary"]:
        cols = []
        for v in VARIANTS:
            c = row[v]
            cols.append("-" if c is None else
                        f"{c['estimate']:+.3f} [{c['ci95'][0]:+.3f}, {c['ci95'][1]:+.3f}]")
        print(f"{row['subset']:4s} {row['contrast']:14s} " + " | ".join(cols))
    print(json.dumps(report["anchor_minus_frozen_means"]))


if __name__ == "__main__":
    main()
